"""Phase 2A tests: NMEA (GGA/RMC/GSV), 4-tier NavIC provenance, EXIF, UAV, UTM 44N."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from PIL.TiffImagePlugin import IFDRational

from backend.app.geospatial.metadata import (
    evaluate_browser_location,
    evaluate_uav_metadata,
    extract_image_exif_position,
)
from backend.app.geospatial.nmea import parse_nmea_log, verify_nmea_checksum
from backend.app.geospatial.projection import is_valid_wgs84, project_to_utm44n
from backend.app.main import create_app
from backend.app.schemas import PositioningTier
from backend.app.storage.repository import DatabaseStore


def _nmea_with_checksum(body: str) -> str:
    """Compute exact NMEA-0183 XOR checksum for a sentence body."""
    chk = 0
    for ch in body:
        chk ^= ord(ch)
    return f"${body}*{chk:02X}"


def _build_jpeg_with_gps_exif(lat_deg: int, lat_min: int, lat_sec: float, lon_deg: int, lon_min: int, lon_sec: float) -> bytes:
    """Create a tiny in-memory JPEG containing standard EXIF GPSInfo IFD."""
    img = Image.new("RGB", (32, 32), color=(20, 80, 140))
    exif = Image.Exif()
    exif[34853] = {
        1: "N",
        2: (IFDRational(lat_deg, 1), IFDRational(lat_min, 1), IFDRational(int(lat_sec * 100), 100)),
        3: "E",
        4: (IFDRational(lon_deg, 1), IFDRational(lon_min, 1), IFDRational(int(lon_sec * 100), 100)),
        5: 0,
        6: IFDRational(15, 1),
        7: (IFDRational(6, 1), IFDRational(15, 1), IFDRational(30, 1)),
        11: IFDRational(12, 10),  # GPSDOP = 1.2
        29: "2026:12:01",
    }
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


class TestPhase2APositioning(unittest.TestCase):
    """Comprehensive tests for NMEA, NavIC provenance, EXIF, UAV, and UTM 44N."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_phase2a.db"
        self.store = DatabaseStore(database_url=f"sqlite:///{db_path.as_posix()}", app_env="local")
        self.app = create_app(store=self.store)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_verified_navic_nmea_gga_rmc_gsv_and_utm44n_projection(self) -> None:
        # Chennai Central ~ 13.0827 N, 80.2707 E -> 1304.9620,N, 08016.2420,E
        log = "\n".join(
            [
                _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIRMC,061530.00,A,1304.9620,N,08016.2420,E,0.2,45.0,011226,,,A"),
                _nmea_with_checksum("GIGSA,A,3,02,03,06,07,,,,,,,,,1.8,1.1,1.4,6"),
                _nmea_with_checksum("GIGSV,1,1,04,02,48,140,42,03,62,215,44,06,35,085,39,07,71,310,45"),
            ]
        )
        res = parse_nmea_log(log, is_simulated=False)
        self.assertEqual(res.validation_status, "verified")
        self.assertEqual(res.positioning_tier, PositioningTier.VERIFIED_NAVIC)
        self.assertTrue(res.navic_verified)
        self.assertEqual(res.utm_crs, "EPSG:32644")
        self.assertTrue(res.in_chennai_bounds)
        self.assertAlmostEqual(res.latitude, 13.0827, places=4)
        self.assertAlmostEqual(res.longitude, 80.2707, places=4)
        # Chennai UTM Zone 44N is roughly Easting ~420,900 m, Northing ~1,446,300 m
        self.assertTrue(415_000 < res.utm_easting_m < 425_000)
        self.assertTrue(1_440_000 < res.utm_northing_m < 1_450_000)
        self.assertEqual(res.gsv_navic_satellites, 4)
        self.assertEqual(res.invalid_line_count, 0)

    def test_gi_talker_alone_downgrades_to_unverified_gnss(self) -> None:
        # $GI talker ID alone without GSA active PRNs and GSV SNR tracking must downgrade
        bare_gi = "\n".join(
            [
                _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIRMC,061530.00,A,1304.9620,N,08016.2420,E,0.2,45.0,011226,,,A"),
            ]
        )
        res = parse_nmea_log(bare_gi, is_simulated=False)
        self.assertEqual(res.validation_status, "unverified_gnss")
        self.assertEqual(res.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(res.navic_verified)
        self.assertEqual(res.utm_crs, "EPSG:32644")

    def test_incomplete_signal_or_system_evidence_downgrades_to_unverified_gnss(self) -> None:
        # 1) Zero/missing SNR in GIGSV
        weak_snr = "\n".join(
            [
                _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIGSA,A,3,02,03,06,07,,,,,,,,,1.8,1.1,1.4,6"),
                _nmea_with_checksum("GIGSV,1,1,04,02,48,140,00,03,62,215,00,06,35,085,,07,71,310,05"),
            ]
        )
        res_weak = parse_nmea_log(weak_snr, is_simulated=False)
        self.assertEqual(res_weak.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(res_weak.navic_verified)

        # 2) Conflicting GSA system_id (1 = GPS instead of 6 = NavIC)
        wrong_sys_id = "\n".join(
            [
                _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIGSA,A,3,02,03,06,07,,,,,,,,,1.8,1.1,1.4,1"),
                _nmea_with_checksum("GIGSV,1,1,04,02,48,140,42,03,62,215,44,06,35,085,39,07,71,310,45"),
            ]
        )
        res_sys = parse_nmea_log(wrong_sys_id, is_simulated=False)
        self.assertEqual(res_sys.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(res_sys.navic_verified)

        # 3) Non-NavIC PRNs (e.g. 25, 29, 30, 31) under GI talker or GSA/GSV mismatch
        bad_svids = "\n".join(
            [
                _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIGSA,A,3,25,29,30,31,,,,,,,,,1.8,1.1,1.4,6"),
                _nmea_with_checksum("GIGSV,1,1,04,02,48,140,42,03,62,215,44,06,35,085,39,07,71,310,45"),
            ]
        )
        res_svid = parse_nmea_log(bad_svids, is_simulated=False)
        self.assertEqual(res_svid.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(res_svid.navic_verified)

    def test_multi_constellation_gn_with_gigsv_never_overclaims_verified_navic(self) -> None:
        # $GNGGA fix + $GIGSV satellites in view must stay MULTI_CONSTELLATION_GNSS
        log = "\n".join(
            [
                _nmea_with_checksum("GNGGA,061530.00,1304.9620,N,08016.2420,E,1,12,0.9,14.2,M,-84.0,M,,"),
                _nmea_with_checksum("GIGSV,1,1,02,02,48,140,42,03,62,215,44"),
            ]
        )
        res = parse_nmea_log(log, is_simulated=False)
        self.assertEqual(res.positioning_tier, PositioningTier.MULTI_CONSTELLATION_GNSS)
        self.assertFalse(res.navic_verified)
        self.assertEqual(res.gsv_navic_satellites, 2)

    def test_invalid_checksum_and_void_fixes_are_rejected(self) -> None:
        bad_checksum = "$GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,*FF"
        ok, _, _ = verify_nmea_checksum(bad_checksum)
        self.assertFalse(ok)

        void_rmc = _nmea_with_checksum("GIRMC,061530.00,V,1304.9620,N,08016.2420,E,0.0,0.0,011226,,,N")
        no_fix_gga = _nmea_with_checksum("GIGGA,061530.00,1304.9620,N,08016.2420,E,0,00,99.9,0.0,M,0.0,M,,")
        incomplete_gga = _nmea_with_checksum("GIGGA,061530.00,1304.9620,N")

        res = parse_nmea_log("\n".join([bad_checksum, void_rmc, no_fix_gga, incomplete_gga]))
        self.assertEqual(res.validation_status, "invalid")
        self.assertEqual(res.positioning_tier, PositioningTier.UNVERIFIED_TELEMETRY)
        self.assertFalse(res.navic_verified)
        self.assertIsNone(res.latitude)
        self.assertEqual(res.valid_fix_count, 0)
        self.assertEqual(res.invalid_line_count, 4)

    def test_empty_nmea_reports_missing(self) -> None:
        res = parse_nmea_log("   \n  ")
        self.assertEqual(res.validation_status, "missing")
        self.assertEqual(res.positioning_tier, PositioningTier.UNVERIFIED_TELEMETRY)

    def test_simulated_nmea_never_promoted_to_verified_navic(self) -> None:
        log = _nmea_with_checksum(
            "GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"
        )
        res = parse_nmea_log(log, is_simulated=True)
        self.assertEqual(res.validation_status, "simulated")
        self.assertEqual(res.positioning_tier, PositioningTier.SIMULATED)
        self.assertFalse(res.navic_verified)

    def test_browser_location_tier_and_utm44n(self) -> None:
        res = evaluate_browser_location(13.0125, 80.2465, accuracy_m=18.5, timestamp_utc="2026-12-01T06:00:00Z")
        self.assertEqual(res.positioning_tier, PositioningTier.BROWSER_FUSED_LOCATION)
        self.assertFalse(res.navic_verified)
        self.assertEqual(res.utm_crs, "EPSG:32644")
        self.assertTrue(res.in_chennai_bounds)
        self.assertEqual(res.reported_accuracy_m, 18.5)

    def test_uav_telemetry_provenance_rules(self) -> None:
        # Coordinates alone must NEVER claim NavIC -> UNVERIFIED_GNSS
        coords_only = evaluate_uav_metadata(13.0125, 80.2465, altitude_m=85.0)
        self.assertEqual(coords_only.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(coords_only.navic_verified)

        # Bare IRNSS claim without fix-mode + signal SNR proof must downgrade
        bare_claim = evaluate_uav_metadata(
            13.0125,
            80.2465,
            altitude_m=85.0,
            constellation_claim="IRNSS",
            navic_svids_in_fix=["I02", "I03", "I06", "I07"],
        )
        self.assertEqual(bare_claim.positioning_tier, PositioningTier.UNVERIFIED_GNSS)
        self.assertFalse(bare_claim.navic_verified)

        # Explicit NavIC SVIDs + IRNSS claim + 3D fix + positive SNR -> VERIFIED_NAVIC
        navic_uav = evaluate_uav_metadata(
            13.0125,
            80.2465,
            altitude_m=85.0,
            constellation_claim="IRNSS",
            navic_svids_in_fix=["I02", "I03", "I06", "I07"],
            fix_mode="3D",
            avg_snr_dbhz=41.5,
            reported_accuracy_m=3.8,
        )
        self.assertEqual(navic_uav.positioning_tier, PositioningTier.VERIFIED_NAVIC)
        self.assertTrue(navic_uav.navic_verified)

        # Simulated SRT telemetry -> SIMULATED
        srt_sim = evaluate_uav_metadata(
            None,
            None,
            srt_text="Frame 12 [latitude: 13.0500] [longitude: 80.2824] [rel_alt: 60.5]",
            is_simulated=True,
        )
        self.assertEqual(srt_sim.positioning_tier, PositioningTier.SIMULATED)
        self.assertAlmostEqual(srt_sim.latitude, 13.05, places=4)
        self.assertEqual(srt_sim.altitude_m, 60.5)

    def test_image_exif_extraction_with_and_without_gps(self) -> None:
        jpeg_with_gps = _build_jpeg_with_gps_exif(13, 4, 57.72, 80, 16, 14.52)
        res_gps = extract_image_exif_position(jpeg_with_gps, "chennai_uav.jpg")
        self.assertEqual(res_gps.positioning_tier, PositioningTier.MULTI_CONSTELLATION_GNSS)
        self.assertFalse(res_gps.navic_verified)
        self.assertAlmostEqual(res_gps.latitude, 13.0827, places=3)
        self.assertEqual(res_gps.utm_crs, "EPSG:32644")
        self.assertEqual(res_gps.altitude_m, 15.0)

        # Image without EXIF GPS
        plain = Image.new("RGB", (16, 16), color=(0, 0, 0))
        buf = io.BytesIO()
        plain.save(buf, format="PNG")
        res_plain = extract_image_exif_position(buf.getvalue(), "no_gps.png")
        self.assertEqual(res_plain.validation_status, "missing")
        self.assertEqual(res_plain.positioning_tier, PositioningTier.UNVERIFIED_TELEMETRY)

    def test_coordinate_validation_bounds(self) -> None:
        self.assertFalse(is_valid_wgs84(95.0, 80.27))
        self.assertFalse(is_valid_wgs84(13.08, 190.0))
        with self.assertRaises(ValueError):
            project_to_utm44n(95.0, 80.27)

    def test_positioning_api_endpoints_and_mode_guardrails(self) -> None:
        # Simulated telemetry cannot enter LIVE mode
        bad_live = self.client.post(
            "/api/positioning/nmea",
            json={
                "raw_nmea": _nmea_with_checksum(
                    "GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"
                ),
                "operating_mode": "LIVE",
                "is_simulated": True,
                "label": "Should Be Blocked",
            },
        )
        self.assertEqual(bad_live.status_code, 400)

        # Valid simulation submission persists under SIMULATION
        ok_sim = self.client.post(
            "/api/positioning/nmea",
            json={
                "raw_nmea": _nmea_with_checksum(
                    "GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,"
                ),
                "operating_mode": "SIMULATION",
                "is_simulated": True,
                "label": "Sim Drill Track",
            },
        )
        self.assertEqual(ok_sim.status_code, 200)
        self.assertEqual(ok_sim.json()["positioning_tier"], "SIMULATED")

        # LIVE records remain isolated (0 simulated records leak into LIVE)
        live_records = self.client.get("/api/positioning/records?mode=LIVE")
        self.assertEqual(live_records.status_code, 200)
        self.assertEqual(live_records.json(), [])

        # EXIF image upload endpoint
        jpeg_bytes = _build_jpeg_with_gps_exif(13, 0, 45.0, 80, 14, 47.4)
        exif_resp = self.client.post(
            "/api/positioning/exif",
            data={"operating_mode": "HISTORICAL", "is_simulated": "false", "label": "Hist Img"},
            files={"file": ("hist.jpg", jpeg_bytes, "image/jpeg")},
        )
        self.assertEqual(exif_resp.status_code, 200)
        self.assertEqual(exif_resp.json()["positioning_tier"], "MULTI_CONSTELLATION_GNSS")


if __name__ == "__main__":
    unittest.main(verbosity=2)

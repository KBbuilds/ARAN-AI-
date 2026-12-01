"""UAV GPS telemetry and Image EXIF GPS metadata parsers."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any

from PIL import ExifTags, Image

from backend.app.geospatial.nmea import (
    MIN_NAVIC_FIX_SATS,
    MIN_NAVIC_SNR_DBHZ,
    normalize_navic_svid,
)
from backend.app.geospatial.projection import is_valid_wgs84, project_to_utm44n
from backend.app.schemas import PositioningTier

_GPS_TAG_ID = 34853  # Standard EXIF GPSInfo IFD tag


@dataclass
class MetadataPositionResult:
    """Normalized positioning output for UAV telemetry, image EXIF, or browser GNSS."""

    source_type: str
    validation_status: str  # "verified", "multi_gnss", "browser_fused", "simulated", "invalid", "missing"
    positioning_tier: PositioningTier
    navic_verified: bool
    latitude: float | None
    longitude: float | None
    utm_easting_m: float | None
    utm_northing_m: float | None
    utm_crs: str | None
    in_chennai_bounds: bool | None
    altitude_m: float | None
    timestamp_utc: str | None
    reported_accuracy_m: float | None
    constellations_detected: list[str]
    provenance_reason: str


def _ratio_to_float(value: Any) -> float:
    """Convert Pillow IFDRational or `(num, den)` tuple to float."""
    if hasattr(value, "numerator") and hasattr(value, "denominator"):
        if value.denominator == 0:
            raise ValueError("Zero denominator in EXIF rational.")
        return float(value.numerator) / float(value.denominator)
    if isinstance(value, tuple) and len(value) == 2:
        if value[1] == 0:
            raise ValueError("Zero denominator in EXIF tuple.")
        return float(value[0]) / float(value[1])
    return float(value)


def _dms_to_decimal(dms: Any, ref: str) -> float | None:
    """Convert EXIF `(deg, min, sec)` + hemisphere ref into decimal degrees."""
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    try:
        deg = _ratio_to_float(dms[0])
        minutes = _ratio_to_float(dms[1])
        sec = _ratio_to_float(dms[2])
    except (TypeError, ValueError):
        return None

    if minutes < 0 or minutes >= 60 or sec < 0 or sec >= 60:
        return None
    decimal = deg + (minutes / 60.0) + (sec / 3600.0)
    ref_clean = str(ref).strip().upper()
    if ref_clean in ("S", "W"):
        decimal = -decimal
    elif ref_clean not in ("N", "E"):
        return None
    return decimal


def extract_image_exif_position(
    image_bytes: bytes,
    filename: str,
    is_simulated: bool = False,
) -> MetadataPositionResult:
    """Extract GPS metadata from an uploaded image using Pillow EXIF IFD."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            exif = img.getexif()
    except Exception as exc:
        return MetadataPositionResult(
            source_type="image_exif",
            validation_status="invalid",
            positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=None,
            reported_accuracy_m=None,
            constellations_detected=[],
            provenance_reason=f"Could not read image '{filename}': {exc}",
        )

    gps_raw = exif.get_ifd(_GPS_TAG_ID) if exif else {}
    if not gps_raw:
        return MetadataPositionResult(
            source_type="image_exif",
            validation_status="missing",
            positioning_tier=PositioningTier.SIMULATED
            if is_simulated
            else PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=None,
            reported_accuracy_m=None,
            constellations_detected=[],
            provenance_reason=f"Image '{filename}' contains no EXIF GPSInfo metadata.",
        )

    gps_named = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_raw.items()}
    lat = _dms_to_decimal(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef", ""))
    lon = _dms_to_decimal(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef", ""))

    if not is_valid_wgs84(lat, lon):
        return MetadataPositionResult(
            source_type="image_exif",
            validation_status="invalid",
            positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=None,
            reported_accuracy_m=None,
            constellations_detected=[],
            provenance_reason=f"Image '{filename}' has incomplete or invalid EXIF GPS coordinates.",
        )

    alt: float | None = None
    if "GPSAltitude" in gps_named:
        try:
            alt = round(_ratio_to_float(gps_named["GPSAltitude"]), 2)
            if gps_named.get("GPSAltitudeRef") in (1, b"\x01"):
                alt = -alt
        except (TypeError, ValueError):
            alt = None

    dop_acc: float | None = None
    if "GPSDOP" in gps_named:
        try:
            dop_acc = round(_ratio_to_float(gps_named["GPSDOP"]) * 5.0, 2)
        except (TypeError, ValueError):
            dop_acc = None

    ts: str | None = None
    date_stamp = gps_named.get("GPSDateStamp")
    time_stamp = gps_named.get("GPSTimeStamp")
    if date_stamp and isinstance(time_stamp, (list, tuple)) and len(time_stamp) == 3:
        try:
            hh = int(_ratio_to_float(time_stamp[0]))
            mm = int(_ratio_to_float(time_stamp[1]))
            ss = int(_ratio_to_float(time_stamp[2]))
            ts = f"{str(date_stamp).replace(':', '-')}T{hh:02d}:{mm:02d}:{ss:02d}Z"
        except (TypeError, ValueError):
            ts = None
    elif exif.get(306):  # DateTime tag fallback
        ts = str(exif.get(306))

    assert lat is not None and lon is not None
    proj = project_to_utm44n(lat, lon)

    if is_simulated:
        tier = PositioningTier.SIMULATED
        val_status = "simulated"
        reason = f"Image '{filename}' EXIF GPS flagged as SIMULATED."
    else:
        tier = PositioningTier.MULTI_CONSTELLATION_GNSS
        val_status = "multi_gnss"
        reason = (
            f"Extracted EXIF GPS from '{filename}'. Standard EXIF GPSInfo does not prove "
            "NavIC constellation lock, so it is classified as Multi-Constellation GNSS."
        )

    return MetadataPositionResult(
        source_type="image_exif",
        validation_status=val_status,
        positioning_tier=tier,
        navic_verified=False,
        latitude=proj.latitude,
        longitude=proj.longitude,
        utm_easting_m=proj.utm_easting_m,
        utm_northing_m=proj.utm_northing_m,
        utm_crs=proj.utm_crs,
        in_chennai_bounds=proj.in_chennai_bounds,
        altitude_m=alt,
        timestamp_utc=ts,
        reported_accuracy_m=dop_acc,
        constellations_detected=["EXIF GPSInfo (Constellation Unspecified)"],
        provenance_reason=reason,
    )


def evaluate_uav_metadata(
    latitude: float | None,
    longitude: float | None,
    altitude_m: float | None = None,
    timestamp_utc: str | None = None,
    reported_accuracy_m: float | None = None,
    constellation_claim: str | None = None,
    navic_svids_in_fix: list[str] | None = None,
    fix_mode: str | None = None,
    avg_snr_dbhz: float | None = None,
    srt_text: str | None = None,
    is_simulated: bool = False,
) -> MetadataPositionResult:
    """Evaluate structured UAV telemetry or DJI/ArduPilot SRT subtitle text."""
    if srt_text and (latitude is None or longitude is None):
        lat_match = re.search(r"latitude\s*[:=]\s*([-+]?\d+(?:\.\d+)?)", srt_text, re.I)
        lon_match = re.search(r"longitude\s*[:=]\s*([-+]?\d+(?:\.\d+)?)", srt_text, re.I)
        alt_match = re.search(r"(?:rel_alt|altitude|alt)\s*[:=]\s*([-+]?\d+(?:\.\d+)?)", srt_text, re.I)
        if lat_match and lon_match:
            latitude = float(lat_match.group(1))
            longitude = float(lon_match.group(1))
        if alt_match and altitude_m is None:
            altitude_m = float(alt_match.group(1))

    if latitude is None or longitude is None:
        return MetadataPositionResult(
            source_type="uav_telemetry",
            validation_status="missing",
            positioning_tier=PositioningTier.SIMULATED
            if is_simulated
            else PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=altitude_m,
            timestamp_utc=timestamp_utc,
            reported_accuracy_m=reported_accuracy_m,
            constellations_detected=[],
            provenance_reason="UAV telemetry is missing latitude or longitude.",
        )

    if not is_valid_wgs84(latitude, longitude):
        return MetadataPositionResult(
            source_type="uav_telemetry",
            validation_status="invalid",
            positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=altitude_m,
            timestamp_utc=timestamp_utc,
            reported_accuracy_m=reported_accuracy_m,
            constellations_detected=[],
            provenance_reason="UAV telemetry coordinates are outside valid WGS84 bounds.",
        )

    proj = project_to_utm44n(latitude, longitude)
    claim_upper = (constellation_claim or "").strip().upper()
    valid_navic_svids = sorted(
        {
            norm
            for sv in (navic_svids_in_fix or [])
            if (norm := normalize_navic_svid(sv)) is not None
        }
    )
    fix_mode_upper = (fix_mode or "").strip().upper()
    valid_fix_mode = fix_mode_upper in ("2D", "3D", "DGPS", "RTK")
    valid_signal = avg_snr_dbhz is not None and avg_snr_dbhz >= MIN_NAVIC_SNR_DBHZ
    has_navic_proof = (
        claim_upper in ("NAVIC", "IRNSS")
        and len(valid_navic_svids) >= MIN_NAVIC_FIX_SATS
        and valid_fix_mode
        and valid_signal
    )

    if is_simulated:
        tier = PositioningTier.SIMULATED
        val_status = "simulated"
        navic_verified = False
        constellations = [constellation_claim or "Simulated UAV GNSS"]
        reason = "UAV telemetry explicitly marked SIMULATED."
    elif has_navic_proof:
        tier = PositioningTier.VERIFIED_NAVIC
        val_status = "verified"
        navic_verified = True
        constellations = ["NavIC/IRNSS"]
        reason = (
            f"UAV telemetry includes {fix_mode_upper} fix, avg SNR {avg_snr_dbhz} dB-Hz, "
            f"and {len(valid_navic_svids)} valid NavIC/IRNSS SVIDs ({', '.join(valid_navic_svids)})."
        )
    elif claim_upper in ("MULTI_GNSS", "GNSS", "NAVIC+GPS", "GPS+GLONASS"):
        tier = PositioningTier.MULTI_CONSTELLATION_GNSS
        val_status = "multi_gnss"
        navic_verified = False
        constellations = [constellation_claim or "Multi-Constellation GNSS"]
        reason = (
            "UAV telemetry indicates multi-constellation GNSS without standalone "
            "verified NavIC proof."
        )
    else:
        tier = PositioningTier.UNVERIFIED_GNSS
        val_status = "unverified_gnss"
        navic_verified = False
        constellations = [constellation_claim or "Unspecified"]
        reason = (
            "Downgraded to UNVERIFIED_GNSS: coordinates or constellation claim lack "
            "sufficient NavIC SVID (>=4), fix-mode (2D/3D), and signal SNR proof."
        )

    return MetadataPositionResult(
        source_type="uav_telemetry",
        validation_status=val_status,
        positioning_tier=tier,
        navic_verified=navic_verified,
        latitude=proj.latitude,
        longitude=proj.longitude,
        utm_easting_m=proj.utm_easting_m,
        utm_northing_m=proj.utm_northing_m,
        utm_crs=proj.utm_crs,
        in_chennai_bounds=proj.in_chennai_bounds,
        altitude_m=altitude_m,
        timestamp_utc=timestamp_utc,
        reported_accuracy_m=reported_accuracy_m,
        constellations_detected=constellations,
        provenance_reason=reason,
    )


def evaluate_browser_location(
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None = None,
    timestamp_utc: str | None = None,
) -> MetadataPositionResult:
    """Validate and project browser navigator.geolocation output (never claims NavIC)."""
    if not is_valid_wgs84(latitude, longitude):
        return MetadataPositionResult(
            source_type="browser_geolocation",
            validation_status="invalid" if (latitude is not None or longitude is not None) else "missing",
            positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=timestamp_utc,
            reported_accuracy_m=accuracy_m,
            constellations_detected=[],
            provenance_reason="Browser geolocation coordinates missing or out of bounds.",
        )

    assert latitude is not None and longitude is not None
    proj = project_to_utm44n(latitude, longitude)
    return MetadataPositionResult(
        source_type="browser_geolocation",
        validation_status="browser_fused",
        positioning_tier=PositioningTier.BROWSER_FUSED_LOCATION,
        navic_verified=False,
        latitude=proj.latitude,
        longitude=proj.longitude,
        utm_easting_m=proj.utm_easting_m,
        utm_northing_m=proj.utm_northing_m,
        utm_crs=proj.utm_crs,
        in_chennai_bounds=proj.in_chennai_bounds,
        altitude_m=None,
        timestamp_utc=timestamp_utc,
        reported_accuracy_m=round(accuracy_m, 2) if accuracy_m is not None else None,
        constellations_detected=["Browser/OS Fused Location (Constellation Hidden)"],
        provenance_reason=(
            "Browser navigator.geolocation provides OS-fused coordinates only; "
            "constellation identity (NavIC vs GPS) cannot be verified by the browser."
        ),
    )

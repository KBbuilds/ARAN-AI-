"""Strict NMEA-0183 GNSS parser (GGA, RMC, GSV) with 4-tier NavIC provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.app.geospatial.projection import is_valid_wgs84, project_to_utm44n
from backend.app.schemas import PositioningTier

TALKER_CONSTELLATION_MAP: dict[str, str] = {
    "GI": "NavIC/IRNSS",
    "GN": "Multi-Constellation GNSS",
    "GP": "GPS",
    "GL": "GLONASS",
    "GA": "Galileo",
    "GB": "BeiDou",
    "BD": "BeiDou",
    "GQ": "QZSS",
}


@dataclass
class GsvSatelliteInfo:
    """Single satellite observation from a GSV sentence."""

    talker_id: str
    constellation: str
    svid: str
    elevation_deg: int | None
    azimuth_deg: int | None
    snr_dbhz: int | None


@dataclass
class ParsedSentence:
    """Structured result for one NMEA sentence line."""

    line_number: int
    raw: str
    talker_id: str | None
    sentence_type: str | None
    checksum_valid: bool
    status: str  # "valid_fix", "valid_gsv", "no_fix", "invalid", "unsupported"
    reason: str
    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    hdop: float | None = None
    fix_quality: int | None = None
    satellites_used: int | None = None
    timestamp_utc: str | None = None
    satellites_in_view: list[GsvSatelliteInfo] = field(default_factory=list)


@dataclass
class NmeaEvaluationResult:
    """Aggregated NMEA log parse + NavIC verification + UTM 44N projection."""

    validation_status: str  # "verified", "multi_gnss", "simulated", "invalid", "missing"
    positioning_tier: PositioningTier
    navic_verified: bool
    constellations_detected: list[str]
    latitude: float | None
    longitude: float | None
    utm_easting_m: float | None
    utm_northing_m: float | None
    utm_crs: str | None
    in_chennai_bounds: bool | None
    altitude_m: float | None
    timestamp_utc: str | None
    hdop: float | None
    reported_accuracy_m: float | None
    accuracy_note: str
    provenance_reason: str
    total_lines: int
    valid_fix_count: int
    valid_gsv_count: int
    invalid_line_count: int
    gsv_navic_satellites: int
    sentences: list[dict[str, Any]]


def verify_nmea_checksum(sentence: str) -> tuple[bool, str, str]:
    """Validate NMEA-0183 XOR checksum. Returns `(is_valid, payload, reason)`."""
    stripped = sentence.strip()
    if not stripped.startswith("$"):
        return False, "", "Missing leading '$' NMEA delimiter."
    if "*" not in stripped:
        return False, "", "Missing '*XX' NMEA checksum."

    body, _, checksum_part = stripped[1:].partition("*")
    if len(checksum_part) < 2:
        return False, "", "Incomplete NMEA checksum."
    expected_hex = checksum_part[:2].upper()

    try:
        expected_val = int(expected_hex, 16)
    except ValueError:
        return False, "", f"Non-hex checksum '{expected_hex}'."

    computed = 0
    for ch in body:
        computed ^= ord(ch)

    if computed != expected_val:
        return False, body, f"Checksum mismatch (computed {computed:02X}, got {expected_hex})."
    return True, body, "Checksum valid."


def _nmea_coord_to_decimal(coord_str: str, hemi: str, is_lat: bool) -> float | None:
    """Convert NMEA DDMM.MMMM / DDDMM.MMMM coordinate to signed decimal degrees."""
    if not coord_str or not hemi:
        return None
    deg_digits = 2 if is_lat else 3
    if len(coord_str) < deg_digits + 2:
        return None
    try:
        degrees = int(coord_str[:deg_digits])
        minutes = float(coord_str[deg_digits:])
    except ValueError:
        return None

    if minutes < 0 or minutes >= 60:
        return None
    decimal = degrees + (minutes / 60.0)
    hemi_upper = hemi.strip().upper()
    if hemi_upper in ("S", "W"):
        decimal = -decimal
    elif hemi_upper not in ("N", "E"):
        return None
    return decimal


def _parse_nmea_time_date(time_str: str, date_str: str | None = None) -> str | None:
    """Format NMEA hhmmss(.ss) and optional ddmmyy into ISO-8601 UTC string."""
    if not time_str or len(time_str) < 6:
        return None
    try:
        hh = int(time_str[0:2])
        mm = int(time_str[2:4])
        ss = int(float(time_str[4:]))
        if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 60):
            return None
        ss = min(ss, 59)
        if date_str and len(date_str) == 6:
            dd = int(date_str[0:2])
            mo = int(date_str[2:4])
            yy = 2000 + int(date_str[4:6])
            dt = datetime(yy, mo, dd, hh, mm, ss, tzinfo=timezone.utc)
            return dt.isoformat()
        return f"T{hh:02d}:{mm:02d}:{ss:02d}Z"
    except ValueError:
        return None


def _safe_int(val: str) -> int | None:
    if not val:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def _safe_float(val: str) -> float | None:
    if not val:
        return None
    try:
        return float(val)
    except ValueError:
        return None


def parse_nmea_sentence(line: str, line_number: int) -> ParsedSentence:
    """Parse a single NMEA sentence supporting GGA, RMC, and GSV."""
    checksum_ok, body, reason = verify_nmea_checksum(line)
    if not checksum_ok:
        return ParsedSentence(
            line_number=line_number,
            raw=line.strip(),
            talker_id=None,
            sentence_type=None,
            checksum_valid=False,
            status="invalid",
            reason=reason,
        )

    fields = body.split(",")
    header = fields[0].upper()
    if len(header) < 5:
        return ParsedSentence(
            line_number=line_number,
            raw=line.strip(),
            talker_id=None,
            sentence_type=None,
            checksum_valid=True,
            status="invalid",
            reason=f"Invalid NMEA header '{header}'.",
        )

    talker_id = header[:2]
    sentence_type = header[2:5]

    if sentence_type == "GGA":
        if len(fields) < 10:
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="invalid",
                reason="Incomplete GGA sentence (fewer than 10 fields).",
            )
        fix_quality = _safe_int(fields[6])
        lat = _nmea_coord_to_decimal(fields[2], fields[3], is_lat=True)
        lon = _nmea_coord_to_decimal(fields[4], fields[5], is_lat=False)
        hdop = _safe_float(fields[8])
        alt = _safe_float(fields[9])
        sats = _safe_int(fields[7])
        ts = _parse_nmea_time_date(fields[1])

        if fix_quality is None or fix_quality <= 0 or fix_quality == 6:
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="no_fix",
                reason=f"GGA has no verified GNSS fix (fix_quality={fields[6] or 'empty'}).",
                fix_quality=fix_quality,
            )
        if not is_valid_wgs84(lat, lon):
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="invalid",
                reason="GGA coordinates missing or out of WGS84 bounds.",
            )
        return ParsedSentence(
            line_number=line_number,
            raw=line.strip(),
            talker_id=talker_id,
            sentence_type=sentence_type,
            checksum_valid=True,
            status="valid_fix",
            reason="Valid GGA fix.",
            latitude=lat,
            longitude=lon,
            altitude_m=alt,
            hdop=hdop,
            fix_quality=fix_quality,
            satellites_used=sats,
            timestamp_utc=ts,
        )

    if sentence_type == "RMC":
        if len(fields) < 10:
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="invalid",
                reason="Incomplete RMC sentence (fewer than 10 fields).",
            )
        rmc_status = fields[2].strip().upper()
        if rmc_status != "A":
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="no_fix",
                reason=f"RMC status is '{rmc_status or 'empty'}' (expected 'A' active).",
            )
        lat = _nmea_coord_to_decimal(fields[3], fields[4], is_lat=True)
        lon = _nmea_coord_to_decimal(fields[5], fields[6], is_lat=False)
        ts = _parse_nmea_time_date(fields[1], fields[9])
        if not is_valid_wgs84(lat, lon):
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="invalid",
                reason="RMC coordinates missing or out of WGS84 bounds.",
            )
        return ParsedSentence(
            line_number=line_number,
            raw=line.strip(),
            talker_id=talker_id,
            sentence_type=sentence_type,
            checksum_valid=True,
            status="valid_fix",
            reason="Valid RMC active fix.",
            latitude=lat,
            longitude=lon,
            timestamp_utc=ts,
        )

    if sentence_type == "GSV":
        if len(fields) < 4:
            return ParsedSentence(
                line_number=line_number,
                raw=line.strip(),
                talker_id=talker_id,
                sentence_type=sentence_type,
                checksum_valid=True,
                status="invalid",
                reason="Incomplete GSV sentence.",
            )
        constellation = TALKER_CONSTELLATION_MAP.get(talker_id, f"Unknown ({talker_id})")
        sats_in_view: list[GsvSatelliteInfo] = []
        sat_fields = fields[4:]
        for idx in range(0, len(sat_fields), 4):
            chunk = sat_fields[idx : idx + 4]
            if not chunk or not chunk[0].strip():
                continue
            sats_in_view.append(
                GsvSatelliteInfo(
                    talker_id=talker_id,
                    constellation=constellation,
                    svid=chunk[0].strip(),
                    elevation_deg=_safe_int(chunk[1]) if len(chunk) > 1 else None,
                    azimuth_deg=_safe_int(chunk[2]) if len(chunk) > 2 else None,
                    snr_dbhz=_safe_int(chunk[3]) if len(chunk) > 3 else None,
                )
            )
        return ParsedSentence(
            line_number=line_number,
            raw=line.strip(),
            talker_id=talker_id,
            sentence_type=sentence_type,
            checksum_valid=True,
            status="valid_gsv",
            reason=f"Valid GSV ({len(sats_in_view)} satellite entries).",
            satellites_in_view=sats_in_view,
        )

    return ParsedSentence(
        line_number=line_number,
        raw=line.strip(),
        talker_id=talker_id,
        sentence_type=sentence_type,
        checksum_valid=True,
        status="unsupported",
        reason=f"Sentence type '{sentence_type}' is not in GGA/RMC/GSV scope.",
    )


def parse_nmea_log(raw_text: str, is_simulated: bool = False) -> NmeaEvaluationResult:
    """Parse an NMEA log, verify NavIC provenance strictly, and project to UTM 44N."""
    raw_lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not raw_lines:
        return NmeaEvaluationResult(
            validation_status="missing",
            positioning_tier=PositioningTier.SIMULATED
            if is_simulated
            else PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            constellations_detected=[],
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=None,
            hdop=None,
            reported_accuracy_m=None,
            accuracy_note="No NMEA sentences supplied.",
            provenance_reason="Empty NMEA payload; cannot verify positioning.",
            total_lines=0,
            valid_fix_count=0,
            valid_gsv_count=0,
            invalid_line_count=0,
            gsv_navic_satellites=0,
            sentences=[],
        )

    parsed: list[ParsedSentence] = [
        parse_nmea_sentence(line, idx + 1) for idx, line in enumerate(raw_lines)
    ]

    valid_fixes = [s for s in parsed if s.status == "valid_fix"]
    valid_gsvs = [s for s in parsed if s.status == "valid_gsv"]
    invalid_lines = [s for s in parsed if s.status in ("invalid", "no_fix")]

    constellations: set[str] = set()
    gsv_navic_svids: set[str] = set()
    for s in parsed:
        if s.checksum_valid and s.talker_id:
            constellations.add(
                TALKER_CONSTELLATION_MAP.get(s.talker_id, f"Talker:{s.talker_id}")
            )
        for sat in s.satellites_in_view:
            if sat.talker_id == "GI":
                gsv_navic_svids.add(sat.svid)

    sentence_summaries = [
        {
            "line": s.line_number,
            "talker_id": s.talker_id,
            "sentence_type": s.sentence_type,
            "checksum_valid": s.checksum_valid,
            "status": s.status,
            "reason": s.reason,
        }
        for s in parsed
    ]

    if not valid_fixes:
        return NmeaEvaluationResult(
            validation_status="invalid" if invalid_lines else "missing",
            positioning_tier=PositioningTier.SIMULATED
            if is_simulated
            else PositioningTier.UNVERIFIED_TELEMETRY,
            navic_verified=False,
            constellations_detected=sorted(constellations),
            latitude=None,
            longitude=None,
            utm_easting_m=None,
            utm_northing_m=None,
            utm_crs=None,
            in_chennai_bounds=None,
            altitude_m=None,
            timestamp_utc=None,
            hdop=None,
            reported_accuracy_m=None,
            accuracy_note="No valid GGA/RMC position fix found.",
            provenance_reason=(
                "No checksum-verified active GGA or RMC fix exists in the NMEA log."
            ),
            total_lines=len(parsed),
            valid_fix_count=0,
            valid_gsv_count=len(valid_gsvs),
            invalid_line_count=len(invalid_lines),
            gsv_navic_satellites=len(gsv_navic_svids),
            sentences=sentence_summaries,
        )

    # Prefer verified GI (NavIC) fix if present, otherwise most recent valid fix
    gi_fixes = [s for s in valid_fixes if s.talker_id == "GI"]
    chosen = gi_fixes[-1] if gi_fixes else valid_fixes[-1]

    # Merge timestamp/altitude/hdop from complementary GGA/RMC fixes if absent on chosen
    hdop = chosen.hdop
    alt = chosen.altitude_m
    ts = chosen.timestamp_utc
    for fix in reversed(valid_fixes):
        if hdop is None and fix.hdop is not None:
            hdop = fix.hdop
        if alt is None and fix.altitude_m is not None:
            alt = fix.altitude_m
        if ts is None or (ts.startswith("T") and fix.timestamp_utc and not fix.timestamp_utc.startswith("T")):
            ts = fix.timestamp_utc

    assert chosen.latitude is not None and chosen.longitude is not None
    proj = project_to_utm44n(chosen.latitude, chosen.longitude)

    reported_acc = round(hdop * 5.0, 2) if hdop is not None else None
    acc_note = (
        f"Estimated horizontal spread from HDOP ({hdop}) * 5m baseline; "
        "NOT a verified 10m ground-truth GCP measurement."
        if hdop is not None
        else "No HDOP/accuracy metric reported in NMEA sentences."
    )

    if is_simulated:
        tier = PositioningTier.SIMULATED
        val_status = "simulated"
        navic_verified = False
        reason = (
            "Explicitly marked as SIMULATED telemetry; synthetic NMEA sentences are never "
            "promoted to VERIFIED_NAVIC."
        )
    elif gi_fixes:
        tier = PositioningTier.VERIFIED_NAVIC
        val_status = "verified"
        navic_verified = True
        reason = (
            f"Verified NavIC fix via checksum-valid $GI{chosen.sentence_type} "
            f"(NavIC GSV satellites observed: {len(gsv_navic_svids)})."
        )
    else:
        tier = PositioningTier.MULTI_CONSTELLATION_GNSS
        val_status = "multi_gnss"
        navic_verified = False
        if gsv_navic_svids:
            reason = (
                f"Active fix uses ${chosen.talker_id}{chosen.sentence_type} "
                f"(non-NavIC-exclusive). Although $GIGSV lists {len(gsv_navic_svids)} "
                "NavIC satellite(s) in view, a $GN/$GP fix alone does not prove NavIC-only lock."
            )
        else:
            reason = (
                f"Active fix uses ${chosen.talker_id}{chosen.sentence_type} "
                f"({TALKER_CONSTELLATION_MAP.get(chosen.talker_id or '', 'GNSS')}); "
                "no verified NavIC ($GI) fix sentence present."
            )

    return NmeaEvaluationResult(
        validation_status=val_status,
        positioning_tier=tier,
        navic_verified=navic_verified,
        constellations_detected=sorted(constellations),
        latitude=proj.latitude,
        longitude=proj.longitude,
        utm_easting_m=proj.utm_easting_m,
        utm_northing_m=proj.utm_northing_m,
        utm_crs=proj.utm_crs,
        in_chennai_bounds=proj.in_chennai_bounds,
        altitude_m=alt,
        timestamp_utc=ts,
        hdop=hdop,
        reported_accuracy_m=reported_acc,
        accuracy_note=acc_note,
        provenance_reason=reason,
        total_lines=len(parsed),
        valid_fix_count=len(valid_fixes),
        valid_gsv_count=len(valid_gsvs),
        invalid_line_count=len(invalid_lines),
        gsv_navic_satellites=len(gsv_navic_svids),
        sentences=sentence_summaries,
    )

"""FastAPI endpoints for NavIC/GNSS verification, EXIF/UAV metadata, and UTM 44N."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from backend.app.config import settings
from backend.app.geospatial.metadata import (
    evaluate_browser_location,
    evaluate_uav_metadata,
    extract_image_exif_position,
)
from backend.app.geospatial.nmea import parse_nmea_log
from backend.app.schemas import (
    BrowserPositionRequest,
    NmeaVerifyRequest,
    OperatingMode,
    PositioningRecordResponse,
    UavTelemetryRequest,
)
from backend.app.storage.repository import DatabaseStore, PersistenceNotConfiguredError

MAX_IMAGE_BYTES = settings.max_upload_bytes
MAX_NMEA_BYTES = 1 * 1024 * 1024    # 1 MB safety guard for NMEA text uploads


def _enforce_mode_truthfulness(operating_mode: OperatingMode, is_simulated: bool) -> bool:
    """Prevent simulated records from entering LIVE mode; enforce SIMULATED in SIMULATION mode."""
    if operating_mode == OperatingMode.LIVE and is_simulated:
        raise HTTPException(
            status_code=400,
            detail="Simulated positioning telemetry cannot be stored under LIVE mode.",
        )
    if operating_mode == OperatingMode.SIMULATION:
        return True
    return is_simulated


def create_positioning_router(db_store: DatabaseStore) -> APIRouter:
    """Create the Phase 2A positioning router bound to `db_store`."""
    router = APIRouter(prefix="/api/positioning", tags=["positioning"])

    @router.post("/nmea", response_model=PositioningRecordResponse)
    def verify_nmea_text(payload: NmeaVerifyRequest) -> PositioningRecordResponse:
        effective_sim = _enforce_mode_truthfulness(
            payload.operating_mode, payload.is_simulated
        )
        evaluated = parse_nmea_log(payload.raw_nmea, is_simulated=effective_sim)
        record = PositioningRecordResponse(
            label=payload.label,
            source_type="nmea",
            operating_mode=payload.operating_mode,
            is_simulated=effective_sim,
            validation_status=evaluated.validation_status,
            positioning_tier=evaluated.positioning_tier,
            navic_verified=evaluated.navic_verified,
            latitude=evaluated.latitude,
            longitude=evaluated.longitude,
            utm_easting_m=evaluated.utm_easting_m,
            utm_northing_m=evaluated.utm_northing_m,
            utm_crs=evaluated.utm_crs,
            in_chennai_bounds=evaluated.in_chennai_bounds,
            altitude_m=evaluated.altitude_m,
            timestamp_utc=evaluated.timestamp_utc,
            reported_accuracy_m=evaluated.reported_accuracy_m,
            hdop=evaluated.hdop,
            constellations_detected=evaluated.constellations_detected,
            provenance_reason=evaluated.provenance_reason,
            accuracy_note=evaluated.accuracy_note,
            nmea_details={
                "total_lines": evaluated.total_lines,
                "valid_fix_count": evaluated.valid_fix_count,
                "valid_gsv_count": evaluated.valid_gsv_count,
                "invalid_line_count": evaluated.invalid_line_count,
                "gsv_navic_satellites": evaluated.gsv_navic_satellites,
                "sentences": evaluated.sentences,
            },
        )
        if payload.persist:
            try:
                saved = db_store.save_positioning_record(record)
                return saved.model_copy(update={"nmea_details": record.nmea_details})
            except PersistenceNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
        return record

    @router.post("/nmea-file", response_model=PositioningRecordResponse)
    async def verify_nmea_file(
        file: UploadFile = File(...),
        operating_mode: OperatingMode = Form(OperatingMode.SIMULATION),
        is_simulated: bool = Form(False),
        label: str = Form("Uploaded NMEA Log"),
    ) -> PositioningRecordResponse:
        raw_bytes = await file.read(MAX_NMEA_BYTES + 1)
        if len(raw_bytes) > MAX_NMEA_BYTES:
            raise HTTPException(status_code=413, detail="NMEA file exceeds 1 MB limit.")
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1", errors="replace")
        return verify_nmea_text(
            NmeaVerifyRequest(
                raw_nmea=text,
                operating_mode=operating_mode,
                is_simulated=is_simulated,
                label=label or (file.filename or "Uploaded NMEA Log"),
                persist=True,
            )
        )

    @router.post("/browser", response_model=PositioningRecordResponse)
    def verify_browser_location(payload: BrowserPositionRequest) -> PositioningRecordResponse:
        if payload.operating_mode == OperatingMode.SIMULATION:
            raise HTTPException(
                status_code=400,
                detail="Browser live geolocation should not be submitted as SIMULATION mode.",
            )
        res = evaluate_browser_location(
            latitude=payload.latitude,
            longitude=payload.longitude,
            accuracy_m=payload.accuracy_m,
            timestamp_utc=payload.timestamp_utc,
        )
        record = PositioningRecordResponse(
            label=payload.label,
            source_type=res.source_type,
            operating_mode=payload.operating_mode,
            is_simulated=False,
            validation_status=res.validation_status,
            positioning_tier=res.positioning_tier,
            navic_verified=res.navic_verified,
            latitude=res.latitude,
            longitude=res.longitude,
            utm_easting_m=res.utm_easting_m,
            utm_northing_m=res.utm_northing_m,
            utm_crs=res.utm_crs,
            in_chennai_bounds=res.in_chennai_bounds,
            altitude_m=res.altitude_m,
            timestamp_utc=res.timestamp_utc,
            reported_accuracy_m=res.reported_accuracy_m,
            constellations_detected=res.constellations_detected,
            provenance_reason=res.provenance_reason,
            accuracy_note=(
                f"Browser-reported horizontal radius: {res.reported_accuracy_m} m "
                "(not a 10m ground-truth GCP evaluation)."
                if res.reported_accuracy_m is not None
                else "No browser accuracy radius provided."
            ),
        )
        if payload.persist:
            try:
                return db_store.save_positioning_record(record)
            except PersistenceNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
        return record

    @router.post("/uav", response_model=PositioningRecordResponse)
    def verify_uav_telemetry(payload: UavTelemetryRequest) -> PositioningRecordResponse:
        effective_sim = _enforce_mode_truthfulness(
            payload.operating_mode, payload.is_simulated
        )
        res = evaluate_uav_metadata(
            latitude=payload.latitude,
            longitude=payload.longitude,
            altitude_m=payload.altitude_m,
            timestamp_utc=payload.timestamp_utc,
            reported_accuracy_m=payload.reported_accuracy_m,
            constellation_claim=payload.constellation_claim,
            navic_svids_in_fix=payload.navic_svids_in_fix,
            fix_mode=payload.fix_mode,
            avg_snr_dbhz=payload.avg_snr_dbhz,
            srt_text=payload.srt_text,
            is_simulated=effective_sim,
        )
        record = PositioningRecordResponse(
            label=payload.label,
            source_type=res.source_type,
            operating_mode=payload.operating_mode,
            is_simulated=effective_sim,
            validation_status=res.validation_status,
            positioning_tier=res.positioning_tier,
            navic_verified=res.navic_verified,
            latitude=res.latitude,
            longitude=res.longitude,
            utm_easting_m=res.utm_easting_m,
            utm_northing_m=res.utm_northing_m,
            utm_crs=res.utm_crs,
            in_chennai_bounds=res.in_chennai_bounds,
            altitude_m=res.altitude_m,
            timestamp_utc=res.timestamp_utc,
            reported_accuracy_m=res.reported_accuracy_m,
            constellations_detected=res.constellations_detected,
            provenance_reason=res.provenance_reason,
            accuracy_note=(
                f"Telemetry-reported accuracy: {res.reported_accuracy_m} m "
                "(not a verified 10m GCP measurement)."
                if res.reported_accuracy_m is not None
                else "No accuracy value reported in UAV telemetry."
            ),
        )
        if payload.persist:
            try:
                return db_store.save_positioning_record(record)
            except PersistenceNotConfiguredError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
        return record

    @router.post("/exif", response_model=PositioningRecordResponse)
    async def verify_image_exif(
        file: UploadFile = File(...),
        operating_mode: OperatingMode = Form(OperatingMode.HISTORICAL),
        is_simulated: bool = Form(False),
        label: str = Form("Image EXIF Check"),
    ) -> PositioningRecordResponse:
        effective_sim = _enforce_mode_truthfulness(operating_mode, is_simulated)
        img_bytes = await file.read(MAX_IMAGE_BYTES + 1)
        if len(img_bytes) > MAX_IMAGE_BYTES:
            max_mb = round(MAX_IMAGE_BYTES / (1024 * 1024), 1)
            raise HTTPException(
                status_code=413,
                detail=f"Image exceeds {max_mb} MB in-memory EXIF inspection limit.",
            )

        filename = file.filename or "uploaded_image"
        res = extract_image_exif_position(img_bytes, filename=filename, is_simulated=effective_sim)
        record = PositioningRecordResponse(
            label=label or filename,
            source_type=res.source_type,
            operating_mode=operating_mode,
            is_simulated=effective_sim,
            validation_status=res.validation_status,
            positioning_tier=res.positioning_tier,
            navic_verified=res.navic_verified,
            latitude=res.latitude,
            longitude=res.longitude,
            utm_easting_m=res.utm_easting_m,
            utm_northing_m=res.utm_northing_m,
            utm_crs=res.utm_crs,
            in_chennai_bounds=res.in_chennai_bounds,
            altitude_m=res.altitude_m,
            timestamp_utc=res.timestamp_utc,
            reported_accuracy_m=res.reported_accuracy_m,
            constellations_detected=res.constellations_detected,
            provenance_reason=res.provenance_reason,
            accuracy_note=(
                f"Estimated from EXIF GPSDOP ({res.reported_accuracy_m} m); "
                "not a verified 10m GCP measurement."
                if res.reported_accuracy_m is not None
                else "EXIF metadata did not include horizontal accuracy."
            ),
        )
        try:
            return db_store.save_positioning_record(record)
        except PersistenceNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.get("/records", response_model=list[PositioningRecordResponse])
    def list_records(
        mode: OperatingMode | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[PositioningRecordResponse]:
        return db_store.list_positioning_records(mode=mode, limit=limit)

    return router

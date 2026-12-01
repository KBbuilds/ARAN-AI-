"""Main FastAPI application entry point for ARAN AI (Phase 1)."""

from __future__ import annotations

import platform
from datetime import datetime, timezone

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.app.agents.registry import agent_registry
from backend.app.config import FRONTEND_DIST_DIR, settings
from backend.app.geospatial.router import create_positioning_router
from backend.app.geospatial.scenarios import get_mode_dataset
from backend.app.schemas import (
    CapabilityStatus,
    DisasterType,
    HealthResponse,
    ModeDatasetResponse,
    ModeStateResponse,
    ModeSwitchRequest,
    OperatingMode,
    SystemOverviewResponse,
)
from backend.app.storage.repository import DatabaseStore
from backend.app.workflows.profiles import list_workflow_profiles

MODE_BANNERS: dict[OperatingMode, tuple[str, str]] = {
    OperatingMode.LIVE: (
        "LIVE MONITORING MODE",
        "Shows only verified ingested feeds. Zero simulated events are mixed into Live view.",
    ),
    OperatingMode.SIMULATION: (
        "SIMULATION MODE (DRILL DATA ONLY)",
        "All scenarios and overlays in this mode are explicitly tagged SIMULATED.",
    ),
    OperatingMode.HISTORICAL: (
        "HISTORICAL DISASTER TESTING MODE",
        "Reserved for replaying and benchmarking past disaster datasets and GCP accuracy.",
    ),
}

POSITIONING_TIERS_DOC = [
    {
        "tier": "VERIFIED_NAVIC",
        "label": "Verified NavIC",
        "rule": (
            "Requires valid NMEA checksum, active fix, GSA NavIC PRNs/System ID 6, "
            "and tracked GIGSV satellites with positive signal SNR (or equivalent UAV proof)."
        ),
    },
    {
        "tier": "MULTI_CONSTELLATION_GNSS",
        "label": "Multi-Constellation GNSS",
        "rule": "Valid multi-GNSS log ($GN...) where NavIC cannot be isolated.",
    },
    {
        "tier": "BROWSER_FUSED_LOCATION",
        "label": "Browser Fused Location",
        "rule": "Web browser geolocation API; constellation hidden by OS.",
    },
    {
        "tier": "SIMULATED",
        "label": "Simulated Positioning",
        "rule": "Synthetic coordinates or drill telemetry, always badged SIMULATED.",
    },
    {
        "tier": "UNVERIFIED_GNSS",
        "label": "Unverified GNSS",
        "rule": "Coordinates or $GI talker ID without sufficient satellite/signal/fix verification.",
    },
]


def create_app(store: DatabaseStore | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    db_store = store or DatabaseStore()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-powered Multi-Disaster Intelligence and Emergency Response System",
    )

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        db_ok = db_store.check_health()
        active_mode, _ = db_store.get_active_mode()
        return HealthResponse(
            status="ok" if db_ok else "degraded",
            app_name=settings.app_name,
            version=settings.app_version,
            app_env=settings.app_env,
            storage_backend=settings.storage_backend,
            active_mode=active_mode,
            python_version=platform.python_version(),
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            capabilities=CapabilityStatus(database="connected" if db_ok else "error"),
        )

    @app.get("/api/mode", response_model=ModeStateResponse, tags=["mode"])
    def get_mode() -> ModeStateResponse:
        active_mode, updated_at = db_store.get_active_mode()
        title, detail = MODE_BANNERS[active_mode]
        return ModeStateResponse(
            active_mode=active_mode,
            is_simulated_mode=(active_mode == OperatingMode.SIMULATION),
            banner_title=title,
            banner_detail=detail,
            updated_at_utc=updated_at,
        )

    @app.post("/api/mode", response_model=ModeStateResponse, tags=["mode"])
    def set_mode(payload: ModeSwitchRequest) -> ModeStateResponse:
        updated_at = db_store.set_active_mode(payload.mode, payload.reason)
        title, detail = MODE_BANNERS[payload.mode]
        return ModeStateResponse(
            active_mode=payload.mode,
            is_simulated_mode=(payload.mode == OperatingMode.SIMULATION),
            banner_title=title,
            banner_detail=detail,
            updated_at_utc=updated_at,
        )

    @app.get("/api/system/overview", response_model=SystemOverviewResponse, tags=["system"])
    def system_overview() -> SystemOverviewResponse:
        return SystemOverviewResponse(
            agents=agent_registry.list_slots(),
            workflows=list_workflow_profiles(),
            positioning_tiers=POSITIONING_TIERS_DOC,
        )

    @app.get("/api/map/data", response_model=ModeDatasetResponse, tags=["map"])
    def map_data(
        mode: OperatingMode | None = Query(default=None),
        disaster: DisasterType | None = Query(default=None),
    ) -> ModeDatasetResponse:
        active_mode = mode if mode is not None else db_store.get_active_mode()[0]
        return get_mode_dataset(active_mode, disaster_filter=disaster)

    app.include_router(create_positioning_router(db_store))

    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.is_file():

        @app.get("/", include_in_schema=False)
        def serve_spa() -> FileResponse:
            return FileResponse(index_file)

    return app


app = create_app()

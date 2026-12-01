"""Pydantic data models and strict enums for ARAN AI."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class OperatingMode(str, Enum):
    """Supported application operating modes."""

    LIVE = "LIVE"
    SIMULATION = "SIMULATION"
    HISTORICAL = "HISTORICAL"


class DisasterType(str, Enum):
    """Supported disaster workflow types."""

    FLOOD = "flood"
    CYCLONE = "cyclone"
    EARTHQUAKE = "earthquake"
    LANDSLIDE = "landslide"
    FIRE = "fire"


class DataSourceType(str, Enum):
    """Strict provenance tag distinguishing real, historical, and simulated records."""

    LIVE = "LIVE"
    SIMULATED = "SIMULATED"
    HISTORICAL = "HISTORICAL"


class PositioningTier(str, Enum):
    """NavIC and GNSS verification provenance hierarchy."""

    VERIFIED_NAVIC = "VERIFIED_NAVIC"
    MULTI_CONSTELLATION_GNSS = "MULTI_CONSTELLATION_GNSS"
    BROWSER_FUSED_LOCATION = "BROWSER_FUSED_LOCATION"
    SIMULATED = "SIMULATED"
    UNVERIFIED_GNSS = "UNVERIFIED_GNSS"
    UNVERIFIED_TELEMETRY = "UNVERIFIED_TELEMETRY"


class CapabilityStatus(BaseModel):
    """Honest status of each ARAN AI subsystem (no untested claims)."""

    backend_api: Literal["operational"] = "operational"
    database: Literal["connected", "unconfigured", "error"]
    mode_selector: Literal["operational"] = "operational"
    cv_detection: Literal["pending_phase_2b"] = "pending_phase_2b"
    navic_verifier: Literal["operational"] = "operational"
    ai_agents: Literal["scaffolded_pending_phase_3"] = "scaffolded_pending_phase_3"
    what_if_simulator: Literal["pending_phase_4"] = "pending_phase_4"
    alternate_routing: Literal["pending_phase_4"] = "pending_phase_4"


class HealthResponse(BaseModel):
    """Response returned by GET /api/health."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    app_env: str
    deployment_platform: str = "local"
    storage_backend: str
    persistence_mode: str = "local_sqlite"
    active_mode: OperatingMode
    python_version: str
    timestamp_utc: str
    warnings: list[str] = Field(default_factory=list)
    capabilities: CapabilityStatus


class ModeSwitchRequest(BaseModel):
    """Request payload for POST /api/mode."""

    mode: OperatingMode
    reason: str = Field(default="User switched mode in dashboard", max_length=200)


class ModeStateResponse(BaseModel):
    """Active operating mode state and mode guidance."""

    active_mode: OperatingMode
    is_simulated_mode: bool
    banner_title: str
    banner_detail: str
    updated_at_utc: str


class AgentSlotInfo(BaseModel):
    """Metadata describing a registered agent slot in the extensible pipeline."""

    agent_id: str
    role: str
    order: int
    slot_type: Literal["core", "extension_ready"]
    requires: list[str]
    produces: str
    status: Literal["scaffolded_phase_3", "extensible_slot"]
    description: str


class WorkflowProfileSummary(BaseModel):
    """Summary of a disaster-specific analysis workflow."""

    disaster_type: DisasterType
    label: str
    primary_evidence: list[str]
    gis_layers: list[str]
    response_focus: str


class SystemOverviewResponse(BaseModel):
    """Overview of modular agents, disaster workflows, and NavIC tiers."""

    agents: list[AgentSlotInfo]
    workflows: list[WorkflowProfileSummary]
    positioning_tiers: list[dict[str, str]]


class MapFeatureRecord(BaseModel):
    """A georeferenced record displayed on the Chennai map."""

    id: str
    title: str
    category: str
    disaster_type: DisasterType
    lat: float
    lon: float
    data_source_type: DataSourceType
    is_simulated: bool
    positioning_tier: PositioningTier
    severity: Literal["info", "low", "moderate", "high"]
    description: str
    source_note: str


class MapCenter(BaseModel):
    """Initial map center and zoom for Chennai."""

    lat: float
    lon: float
    zoom: int


class ModeDatasetResponse(BaseModel):
    """Mode-specific records returned to the Chennai map and dashboard."""

    mode: OperatingMode
    disaster_filter: DisasterType | None
    map_center: MapCenter
    record_count: int
    empty_state_message: str | None
    records: list[MapFeatureRecord]


class NmeaVerifyRequest(BaseModel):
    """Request payload for verifying raw NMEA-0183 GGA/RMC/GSV telemetry."""

    raw_nmea: str = Field(min_length=1, max_length=100_000)
    operating_mode: OperatingMode = OperatingMode.SIMULATION
    is_simulated: bool = False
    label: str = Field(default="NMEA Log Submission", max_length=120)
    persist: bool = True


class BrowserPositionRequest(BaseModel):
    """Browser navigator.geolocation reading."""

    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    timestamp_utc: str | None = None
    operating_mode: OperatingMode = OperatingMode.LIVE
    label: str = Field(default="Browser Live Geolocation", max_length=120)
    persist: bool = True


class UavTelemetryRequest(BaseModel):
    """Structured UAV GPS or SRT telemetry submission."""

    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    timestamp_utc: str | None = None
    reported_accuracy_m: float | None = None
    constellation_claim: str | None = None
    navic_svids_in_fix: list[str] = Field(default_factory=list)
    fix_mode: str | None = None
    avg_snr_dbhz: float | None = None
    srt_text: str | None = Field(default=None, max_length=50_000)
    operating_mode: OperatingMode = OperatingMode.SIMULATION
    is_simulated: bool = False
    label: str = Field(default="UAV Telemetry Submission", max_length=120)
    persist: bool = True


class PositioningRecordResponse(BaseModel):
    """Stored or evaluated positioning record with UTM 44N & provenance tier."""

    id: str | None = None
    label: str
    source_type: str
    operating_mode: OperatingMode
    is_simulated: bool
    validation_status: str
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
    hdop: float | None = None
    constellations_detected: list[str]
    provenance_reason: str
    accuracy_note: str
    created_at_utc: str | None = None
    nmea_details: dict[str, Any] | None = None

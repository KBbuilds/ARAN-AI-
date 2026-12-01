"""Mode-segregated map data provider for Phase 1.

Strict truthfulness rule:
- LIVE mode never injects fake disaster incidents (returns 0 records until Phase 2 ingestion).
- SIMULATION mode clearly tags every item as SIMULATED.
- HISTORICAL mode clearly tags items as HISTORICAL benchmark anchors.
"""

from __future__ import annotations

from backend.app.config import settings
from backend.app.schemas import (
    DataSourceType,
    DisasterType,
    MapCenter,
    MapFeatureRecord,
    ModeDatasetResponse,
    OperatingMode,
    PositioningTier,
)

_SIMULATED_RECORDS: list[MapFeatureRecord] = [
    MapFeatureRecord(
        id="sim-flood-adyar-01",
        title="SIMULATED: Adyar Riverbank Flood Drill Zone",
        category="Simulated Training Scenario",
        disaster_type=DisasterType.FLOOD,
        lat=13.0125,
        lon=80.2465,
        data_source_type=DataSourceType.SIMULATED,
        is_simulated=True,
        positioning_tier=PositioningTier.SIMULATED,
        severity="high",
        description="Synthetic flood drill anchor used to test map layers and mode separation.",
        source_note="SIMULATED DATA — Not a real emergency event.",
    ),
    MapFeatureRecord(
        id="sim-cyclone-ennore-02",
        title="SIMULATED: North Chennai Coastal Surge Drill",
        category="Simulated Training Scenario",
        disaster_type=DisasterType.CYCLONE,
        lat=13.1950,
        lon=80.3210,
        data_source_type=DataSourceType.SIMULATED,
        is_simulated=True,
        positioning_tier=PositioningTier.SIMULATED,
        severity="moderate",
        description="Synthetic coastal cyclone drill zone along North Chennai shoreline.",
        source_note="SIMULATED DATA — Not a real emergency event.",
    ),
    MapFeatureRecord(
        id="sim-fire-guindy-03",
        title="SIMULATED: Guindy Industrial Fire Drill",
        category="Simulated Training Scenario",
        disaster_type=DisasterType.FIRE,
        lat=13.0102,
        lon=80.2157,
        data_source_type=DataSourceType.SIMULATED,
        is_simulated=True,
        positioning_tier=PositioningTier.SIMULATED,
        severity="moderate",
        description="Synthetic industrial smoke/fire drill marker for workflow testing.",
        source_note="SIMULATED DATA — Not a real emergency event.",
    ),
]

_HISTORICAL_RECORDS: list[MapFeatureRecord] = [
    MapFeatureRecord(
        id="hist-chennai-velachery-2015",
        title="HISTORICAL BENCHMARK SLOT: Velachery Flood Test Area",
        category="Historical Reference Zone",
        disaster_type=DisasterType.FLOOD,
        lat=12.9815,
        lon=80.2180,
        data_source_type=DataSourceType.HISTORICAL,
        is_simulated=False,
        positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
        severity="info",
        description="Designated historical flood replay anchor awaiting Phase 2 imagery & GCP upload.",
        source_note="HISTORICAL TEST SLOT — Placeholder coordinates only; no CV detections run yet.",
    ),
    MapFeatureRecord(
        id="hist-chennai-marina-2016",
        title="HISTORICAL BENCHMARK SLOT: Marina Coastal Cyclone Area",
        category="Historical Reference Zone",
        disaster_type=DisasterType.CYCLONE,
        lat=13.0500,
        lon=80.2824,
        data_source_type=DataSourceType.HISTORICAL,
        is_simulated=False,
        positioning_tier=PositioningTier.UNVERIFIED_TELEMETRY,
        severity="info",
        description="Designated historical cyclone replay anchor awaiting Phase 2 benchmark dataset.",
        source_note="HISTORICAL TEST SLOT — Placeholder coordinates only; no CV detections run yet.",
    ),
]


def get_mode_dataset(
    mode: OperatingMode,
    disaster_filter: DisasterType | None = None,
) -> ModeDatasetResponse:
    """Return strictly mode-appropriate map records for Chennai."""
    center = MapCenter(
        lat=settings.chennai_lat,
        lon=settings.chennai_lon,
        zoom=settings.chennai_default_zoom,
    )

    if mode == OperatingMode.LIVE:
        return ModeDatasetResponse(
            mode=mode,
            disaster_filter=disaster_filter,
            map_center=center,
            record_count=0,
            empty_state_message=(
                "Live Monitoring Mode is active with 0 ingested events. "
                "No fake live disaster data is shown. Telemetry and imagery ingestion "
                "will be connected in Phase 2."
            ),
            records=[],
        )

    source = _SIMULATED_RECORDS if mode == OperatingMode.SIMULATION else _HISTORICAL_RECORDS
    filtered = [
        rec for rec in source if disaster_filter is None or rec.disaster_type == disaster_filter
    ]
    empty_msg = None
    if not filtered:
        empty_msg = (
            f"No {mode.value.lower()} records match filter '{disaster_filter.value}' in Phase 1."
            if disaster_filter
            else None
        )

    return ModeDatasetResponse(
        mode=mode,
        disaster_filter=disaster_filter,
        map_center=center,
        record_count=len(filtered),
        empty_state_message=empty_msg,
        records=filtered,
    )

"""Disaster-specific workflow definitions for Chennai and future regions."""

from __future__ import annotations

from backend.app.schemas import DisasterType, WorkflowProfileSummary

WORKFLOW_PROFILES: dict[DisasterType, WorkflowProfileSummary] = {
    DisasterType.FLOOD: WorkflowProfileSummary(
        disaster_type=DisasterType.FLOOD,
        label="Flood Response Workflow",
        primary_evidence=[
            "Water-extent masks",
            "Submerged vehicles & waterlogged roads",
            "People stranded on rooftops / elevated structures",
        ],
        gis_layers=["Adyar, Cooum & Buckingham Canal", "Elevation DEM", "Relief shelters"],
        response_focus="Identify isolated pockets, boat-accessible routes, and flood-free hospital detours.",
    ),
    DisasterType.CYCLONE: WorkflowProfileSummary(
        disaster_type=DisasterType.CYCLONE,
        label="Cyclone Response Workflow",
        primary_evidence=[
            "Wind-damaged roofs & structures",
            "Uprooted trees & downed utility poles blocking roads",
            "Coastal storm-surge inundation fringes",
        ],
        gis_layers=["Bay of Bengal surge buffer", "Arterial corridors", "Cyclone shelters"],
        response_focus="Separate coastal surge triage from inland wind-debris road clearance.",
    ),
    DisasterType.EARTHQUAKE: WorkflowProfileSummary(
        disaster_type=DisasterType.EARTHQUAKE,
        label="Earthquake Response Workflow",
        primary_evidence=[
            "Collapsed or tilted structures",
            "Rubble piles obstructing narrow streets",
            "Pre- vs. post-event building footprint mismatch",
        ],
        gis_layers=["Urban building density", "Alluvial/coastal liquefaction zones", "Trauma hospitals"],
        response_focus="Prioritize heavy USAR targets and flag narrow-lane ambulance blockages.",
    ),
    DisasterType.LANDSLIDE: WorkflowProfileSummary(
        disaster_type=DisasterType.LANDSLIDE,
        label="Landslide Response Workflow",
        primary_evidence=[
            "Slope-failure scars",
            "Mud & rock runout paths",
            "Buried road corridors near slopes",
        ],
        gis_layers=["Terrain slope gradient (DEM)", "Uphill/downhill exclusion buffers"],
        response_focus="Enforce runout danger zones and secondary-slide safe detour routing.",
    ),
    DisasterType.FIRE: WorkflowProfileSummary(
        disaster_type=DisasterType.FIRE,
        label="Fire Response Workflow",
        primary_evidence=[
            "Flame & thermal hotspots",
            "Dense smoke plumes",
            "Proximity to residential or industrial/fuel sites",
        ],
        gis_layers=["Wind spread vector", "Fire stations & water sources", "Burn-unit hospitals"],
        response_focus="Compute downwind evacuation buffers and route fire tenders safely.",
    ),
}


def list_workflow_profiles() -> list[WorkflowProfileSummary]:
    """Return all configured disaster workflow summaries."""
    return list(WORKFLOW_PROFILES.values())

"""Extensible multi-agent registry for ARAN AI.

Defines the shared `BaseAgent` contract and `AgentRegistry` so new specialized
agents (such as DisasterClassificationAgent or ResourcePlanningAgent) can be
registered cleanly in Phase 3 without redesigning the orchestrator or UI.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.app.schemas import AgentSlotInfo


class BaseAgent(ABC):
    """Contract that every ARAN AI reasoning agent implements."""

    agent_id: str
    role: str
    order: int
    requires: list[str]
    produces: str
    description: str

    @abstractmethod
    def run(self, blackboard: dict[str, Any]) -> dict[str, Any]:
        """Execute agent reasoning using verified context from `blackboard`."""


class AgentRegistry:
    """Ordered registry of collaborating AI agents and extension slots."""

    def __init__(self) -> None:
        self._slots: list[AgentSlotInfo] = [
            AgentSlotInfo(
                agent_id="disaster_classifier",
                role="Disaster Classification (Extension Slot A)",
                order=0,
                slot_type="extension_ready",
                requires=["keyframes", "telemetry_metadata"],
                produces="disaster_classification",
                status="extensible_slot",
                description="Optional plug-in agent to auto-classify hazard type from imagery.",
            ),
            AgentSlotInfo(
                agent_id="image_interpreter",
                role="Image Interpreter Agent",
                order=1,
                slot_type="core",
                requires=["keyframes", "cv_detections"],
                produces="scene_interpretation",
                status="scaffolded_phase_3",
                description="Summarizes visible hazards, people/vehicle counts, and occlusions.",
            ),
            AgentSlotInfo(
                agent_id="damage_analyst",
                role="Damage Analyst Agent",
                order=2,
                slot_type="core",
                requires=["scene_interpretation", "workflow_profile"],
                produces="damage_assessment",
                status="scaffolded_phase_3",
                description="Grades building, road, and critical infrastructure severity.",
            ),
            AgentSlotInfo(
                agent_id="spatial_reasoner",
                role="Spatial Reasoner Agent",
                order=3,
                slot_type="core",
                requires=["damage_assessment", "gis_context"],
                produces="spatial_impact",
                status="scaffolded_phase_3",
                description="Evaluates cut-off zones, facility impact, and accessible corridors.",
            ),
            AgentSlotInfo(
                agent_id="prioritisation_planner",
                role="Prioritisation & Response Planner Agent",
                order=4,
                slot_type="core",
                requires=["spatial_impact", "deterministic_scores"],
                produces="rescue_priorities",
                status="scaffolded_phase_3",
                description="Ranks rescue targets with evidence-cited explanations and fallback.",
            ),
            AgentSlotInfo(
                agent_id="resource_planner",
                role="Resource Planning (Extension Slot B)",
                order=5,
                slot_type="extension_ready",
                requires=["rescue_priorities", "facility_inventory"],
                produces="resource_allocation",
                status="extensible_slot",
                description="Optional plug-in agent to assign boats, ambulances, and NDRF teams.",
            ),
        ]

    def list_slots(self) -> list[AgentSlotInfo]:
        """Return registered agent slots in execution order."""
        return sorted(self._slots, key=lambda slot: slot.order)


agent_registry = AgentRegistry()

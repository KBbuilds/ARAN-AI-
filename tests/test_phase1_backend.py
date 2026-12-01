"""Phase 1 backend API and persistence tests for ARAN AI."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.storage.repository import DatabaseStore


class TestPhase1Backend(unittest.TestCase):
    """Verify FastAPI health, mode switching, strict live-data separation, and overview."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self._tmpdir.name) / "test_aran.db"
        self.store = DatabaseStore(database_url=f"sqlite:///{db_path.as_posix()}", app_env="local")
        self.app = create_app(store=self.store)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_health_endpoint_reports_honest_capabilities(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["capabilities"]["database"], "connected")
        self.assertEqual(data["capabilities"]["navic_verifier"], "operational")
        self.assertEqual(data["capabilities"]["cv_detection"], "pending_phase_2b")
        self.assertEqual(data["capabilities"]["ai_agents"], "scaffolded_pending_phase_3")

    def test_mode_switching_persists_across_requests(self) -> None:
        resp_initial = self.client.get("/api/mode")
        self.assertEqual(resp_initial.status_code, 200)
        self.assertEqual(resp_initial.json()["active_mode"], "SIMULATION")

        resp_live = self.client.post(
            "/api/mode",
            json={"mode": "LIVE", "reason": "Test switch to Live Monitoring"},
        )
        self.assertEqual(resp_live.status_code, 200)
        self.assertEqual(resp_live.json()["active_mode"], "LIVE")
        self.assertFalse(resp_live.json()["is_simulated_mode"])

        resp_check = self.client.get("/api/mode")
        self.assertEqual(resp_check.json()["active_mode"], "LIVE")

        resp_hist = self.client.post(
            "/api/mode",
            json={"mode": "HISTORICAL", "reason": "Test switch to Historical"},
        )
        self.assertEqual(resp_hist.status_code, 200)
        self.assertEqual(resp_hist.json()["active_mode"], "HISTORICAL")

    def test_live_mode_never_returns_fake_disaster_data(self) -> None:
        resp = self.client.get("/api/map/data?mode=LIVE")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "LIVE")
        self.assertEqual(data["record_count"], 0)
        self.assertEqual(data["records"], [])
        self.assertIn("No fake live disaster data", data["empty_state_message"])

    def test_simulation_and_historical_data_are_strictly_labeled(self) -> None:
        sim_resp = self.client.get("/api/map/data?mode=SIMULATION&disaster=flood")
        self.assertEqual(sim_resp.status_code, 200)
        sim_data = sim_resp.json()
        self.assertGreaterEqual(sim_data["record_count"], 1)
        for rec in sim_data["records"]:
            self.assertEqual(rec["data_source_type"], "SIMULATED")
            self.assertTrue(rec["is_simulated"])
            self.assertEqual(rec["disaster_type"], "flood")

        hist_resp = self.client.get("/api/map/data?mode=HISTORICAL")
        self.assertEqual(hist_resp.status_code, 200)
        hist_data = hist_resp.json()
        self.assertGreaterEqual(hist_data["record_count"], 1)
        for rec in hist_data["records"]:
            self.assertEqual(rec["data_source_type"], "HISTORICAL")
            self.assertFalse(rec["is_simulated"])

    def test_system_overview_exposes_extensible_agents_and_workflows(self) -> None:
        resp = self.client.get("/api/system/overview")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        agent_ids = {a["agent_id"] for a in data["agents"]}
        self.assertIn("image_interpreter", agent_ids)
        self.assertIn("damage_analyst", agent_ids)
        self.assertIn("spatial_reasoner", agent_ids)
        self.assertIn("prioritisation_planner", agent_ids)
        self.assertIn("disaster_classifier", agent_ids)
        self.assertIn("resource_planner", agent_ids)

        workflow_types = {w["disaster_type"] for w in data["workflows"]}
        self.assertEqual(
            workflow_types,
            {"flood", "cyclone", "earthquake", "landslide", "fire"},
        )

    def test_production_mode_rejects_sqlite_ephemeral_storage(self) -> None:
        with self.assertRaises(RuntimeError):
            DatabaseStore(database_url="sqlite:///./local.db", app_env="production")


if __name__ == "__main__":
    unittest.main(verbosity=2)

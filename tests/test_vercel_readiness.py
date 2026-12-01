"""Tests for Vercel serverless readiness, external DB enforcement, and security."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from api.index import app as vercel_app
from backend.app.main import create_app
from backend.app.storage.repository import DatabaseStore

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestVercelReadiness(unittest.TestCase):
    """Verify Vercel configuration, honest DB checks, and zero leaked secrets/localhost."""

    def test_vercel_entrypoint_and_config_files_exist(self) -> None:
        self.assertIsNotNone(vercel_app)
        vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual(vercel_cfg["outputDirectory"], "frontend/dist")
        sources = [r["source"] for r in vercel_cfg["rewrites"]]
        self.assertIn("/api/(.*)", sources)
        self.assertTrue((REPO_ROOT / "requirements.txt").is_file())
        self.assertTrue((REPO_ROOT / ".vercelignore").is_file())

    def test_production_without_postgres_blocks_ephemeral_writes_honestly(self) -> None:
        store = DatabaseStore(database_url="", app_env="production")
        app = create_app(store=store)
        client = TestClient(app)

        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        data = health.json()
        self.assertEqual(data["status"], "degraded")
        self.assertEqual(data["capabilities"]["database"], "unconfigured")
        self.assertEqual(data["persistence_mode"], "unconfigured_ephemeral_blocked")
        self.assertTrue(any("DATABASE_URL" in w for w in data["warnings"]))

        # Read-only map endpoint still works
        map_resp = client.get("/api/map/data?mode=SIMULATION")
        self.assertEqual(map_resp.status_code, 200)

        # Persistent writes MUST return 503 instead of writing to ephemeral disk
        mode_resp = client.post("/api/mode", json={"mode": "LIVE", "reason": "Test"})
        self.assertEqual(mode_resp.status_code, 503)

        nmea_persist = client.post(
            "/api/positioning/nmea",
            json={
                "raw_nmea": "$GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,*6A",
                "operating_mode": "SIMULATION",
                "is_simulated": True,
                "persist": True,
            },
        )
        self.assertEqual(nmea_persist.status_code, 503)

        # Stateless verification (persist=False) still returns honest evaluation
        nmea_stateless = client.post(
            "/api/positioning/nmea",
            json={
                "raw_nmea": "$GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,*6A",
                "operating_mode": "SIMULATION",
                "is_simulated": True,
                "persist": False,
            },
        )
        self.assertEqual(nmea_stateless.status_code, 200)
        self.assertEqual(nmea_stateless.json()["positioning_tier"], "SIMULATED")

    def test_frontend_source_has_no_hardcoded_localhost_or_secrets(self) -> None:
        src_files = list((REPO_ROOT / "frontend" / "src").rglob("*"))
        for path in src_files:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("127.0.0.1", text, f"Found 127.0.0.1 in {path}")
            self.assertNotIn("localhost", text, f"Found localhost in {path}")
            self.assertNotIn("GEMINI_API_KEY", text, f"Found GEMINI_API_KEY in {path}")
            self.assertNotIn("DATABASE_URL", text, f"Found DATABASE_URL in {path}")
            self.assertNotIn("POSTGRES_URL", text, f"Found POSTGRES_URL in {path}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

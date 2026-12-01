"""Phase 0 verification tests for ARAN AI environment and repository guardrails."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_repo_guardrails  # noqa: E402


class TestPhase0Guardrails(unittest.TestCase):
    """Verify Python environment, single-branch Git setup, and <10 MB safety rules."""

    def test_python_version_is_3_12_or_newer(self) -> None:
        self.assertGreaterEqual(sys.version_info[:2], (3, 12))

    def test_repo_guardrails_pass(self) -> None:
        passed, errors, stats = check_repo_guardrails.run_all_checks(REPO_ROOT)
        self.assertTrue(passed, f"Guardrail errors: {errors}")
        self.assertLess(stats["total_bytes"], check_repo_guardrails.MAX_REPO_BYTES)

    def test_sensitive_and_large_patterns_are_gitignored(self) -> None:
        sample_ignored = [
            ".env",
            ".venv/Scripts/python.exe",
            "node_modules/leaflet/package.json",
            "local_storage/test.db",
            "models/detector.onnx",
            "data/imagery/chennai.tif",
            "data/videos/uav_sample.mp4",
        ]
        for rel_path in sample_ignored:
            result = subprocess.run(
                ["git", "check-ignore", "-q", rel_path],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"Expected '{rel_path}' to be ignored by .gitignore.",
            )

    def test_required_docs_and_modes_exist(self) -> None:
        roadmap = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
        for keyword in (
            "Live Monitoring Mode",
            "Simulation Mode",
            "Historical Disaster Testing",
            "VERIFIED_NAVIC",
            "MULTI_CONSTELLATION_GNSS",
            "BROWSER_FUSED_LOCATION",
            "SIMULATED",
            "Cloud SQL",
            "Google Cloud Storage",
        ):
            self.assertIn(keyword, roadmap)
        self.assertTrue((REPO_ROOT / ".env.example").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)

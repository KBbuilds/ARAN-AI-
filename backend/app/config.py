"""Configuration settings for ARAN AI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_name: str = "ARAN AI"
    app_version: str = "0.1.0-phase1"
    app_env: str = os.getenv("APP_ENV", "local")
    port: int = int(os.getenv("PORT", "8080"))
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(BASE_DIR / 'local_storage' / 'aran_local.db').as_posix()}",
    )
    storage_backend: str = os.getenv("STORAGE_BACKEND", "local")
    local_storage_dir: Path = Path(
        os.getenv("LOCAL_STORAGE_DIR", str(BASE_DIR / "local_storage"))
    )
    default_operating_mode: str = os.getenv("DEFAULT_OPERATING_MODE", "SIMULATION")
    chennai_lat: float = 13.0827
    chennai_lon: float = 80.2707
    chennai_default_zoom: int = 12


settings = Settings()

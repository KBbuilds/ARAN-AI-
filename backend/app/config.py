"""Configuration settings for ARAN AI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"


def _resolve_is_vercel() -> bool:
    return os.getenv("VERCEL") == "1" or bool(os.getenv("VERCEL_ENV"))


def _resolve_database_url(app_env: str, is_vercel: bool) -> str:
    explicit = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
    if explicit.strip():
        return explicit.strip()
    if app_env == "production" or is_vercel:
        return ""
    return f"sqlite:///{(BASE_DIR / 'local_storage' / 'aran_local.db').as_posix()}"


def _parse_allowed_origins() -> tuple[str, ...]:
    raw = os.getenv("ALLOWED_ORIGINS", "")
    return tuple(origin.strip() for origin in raw.split(",") if origin.strip())


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_name: str = "ARAN AI"
    app_version: str = "0.2.0-phase2a-vercel"
    app_env: str = os.getenv("APP_ENV", "production" if _resolve_is_vercel() else "local")
    is_vercel: bool = _resolve_is_vercel()
    is_production: bool = app_env == "production" or is_vercel
    port: int = int(os.getenv("PORT", "8080"))
    database_url: str = _resolve_database_url(
        os.getenv("APP_ENV", "production" if _resolve_is_vercel() else "local"),
        _resolve_is_vercel(),
    )
    storage_backend: str = os.getenv(
        "STORAGE_BACKEND",
        "ephemeral_disabled" if (os.getenv("APP_ENV") == "production" or _resolve_is_vercel()) else "local",
    )
    local_storage_dir: Path = Path(
        os.getenv("LOCAL_STORAGE_DIR", str(BASE_DIR / "local_storage"))
    )
    default_operating_mode: str = os.getenv("DEFAULT_OPERATING_MODE", "SIMULATION")
    allowed_origins: tuple[str, ...] = _parse_allowed_origins()
    max_upload_bytes: int = (
        4 * 1024 * 1024 if _resolve_is_vercel() else 15 * 1024 * 1024
    )
    chennai_lat: float = 13.0827
    chennai_lon: float = 80.2707
    chennai_default_zoom: int = 12


settings = Settings()

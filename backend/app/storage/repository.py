"""Persistence abstraction for ARAN AI.

Uses local SQLite (`local_storage/aran_local.db`) when `APP_ENV=local` and enforces
external PostgreSQL (`DATABASE_URL`) in production so Cloud Run never relies on
ephemeral local container storage.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from backend.app.config import settings
from backend.app.schemas import OperatingMode, PositioningRecordResponse, PositioningTier


class DatabaseStore:
    """Lightweight persistence repository for application state and mode audit logs."""

    def __init__(self, database_url: str | None = None, app_env: str | None = None) -> None:
        self.database_url = database_url or settings.database_url
        self.app_env = app_env or settings.app_env
        self._sqlite_path: Path | None = None

        if self.database_url.startswith("sqlite:///"):
            if self.app_env == "production":
                raise RuntimeError(
                    "SQLite cannot be used in Cloud Run production. "
                    "Configure PostgreSQL + PostGIS via DATABASE_URL."
                )
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            self._sqlite_path = Path(raw_path)
            self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_sqlite_schema()

    @contextmanager
    def _connect_sqlite(self) -> Iterator[sqlite3.Connection]:
        if self._sqlite_path is None:
            raise RuntimeError("SQLite path is not configured.")
        conn = sqlite3.connect(self._sqlite_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_sqlite_schema(self) -> None:
        with self._connect_sqlite() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mode_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mode TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS positioning_records (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    operating_mode TEXT NOT NULL,
                    is_simulated INTEGER NOT NULL,
                    validation_status TEXT NOT NULL,
                    positioning_tier TEXT NOT NULL,
                    navic_verified INTEGER NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    utm_easting_m REAL,
                    utm_northing_m REAL,
                    utm_crs TEXT,
                    in_chennai_bounds INTEGER,
                    altitude_m REAL,
                    timestamp_utc TEXT,
                    reported_accuracy_m REAL,
                    hdop REAL,
                    constellations_json TEXT NOT NULL,
                    provenance_reason TEXT NOT NULL,
                    accuracy_note TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            existing = conn.execute(
                "SELECT value FROM app_state WHERE key = 'active_mode'"
            ).fetchone()
            if existing is None:
                now = datetime.now(timezone.utc).isoformat()
                default_mode = settings.default_operating_mode
                conn.execute(
                    "INSERT INTO app_state (key, value, updated_at_utc) VALUES (?, ?, ?)",
                    ("active_mode", default_mode, now),
                )
                conn.execute(
                    "INSERT INTO mode_audit_log (mode, reason, created_at_utc) VALUES (?, ?, ?)",
                    (default_mode, "Initial system startup default", now),
                )
            conn.commit()

    def check_health(self) -> bool:
        """Verify database connectivity."""
        try:
            if self._sqlite_path is not None:
                with self._connect_sqlite() as conn:
                    conn.execute("SELECT 1").fetchone()
                return True
            return False
        except sqlite3.Error:
            return False

    def get_active_mode(self) -> tuple[OperatingMode, str]:
        """Return the current `(OperatingMode, updated_at_utc)`."""
        with self._connect_sqlite() as conn:
            row = conn.execute(
                "SELECT value, updated_at_utc FROM app_state WHERE key = 'active_mode'"
            ).fetchone()
        if row is None:
            now = datetime.now(timezone.utc).isoformat()
            return OperatingMode(settings.default_operating_mode), now
        return OperatingMode(row["value"]), row["updated_at_utc"]

    def set_active_mode(self, mode: OperatingMode, reason: str) -> str:
        """Persist a new active operating mode and record an audit trail entry."""
        now = datetime.now(timezone.utc).isoformat()
        with self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT INTO app_state (key, value, updated_at_utc)
                VALUES ('active_mode', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (mode.value, now),
            )
            conn.execute(
                "INSERT INTO mode_audit_log (mode, reason, created_at_utc) VALUES (?, ?, ?)",
                (mode.value, reason, now),
            )
            conn.commit()
        return now

    def save_positioning_record(self, record: PositioningRecordResponse) -> PositioningRecordResponse:
        """Persist a verified/evaluated positioning record and return it with ID & timestamp."""
        rec_id = record.id or f"pos-{uuid.uuid4().hex[:10]}"
        created_at = record.created_at_utc or datetime.now(timezone.utc).isoformat()
        with self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT INTO positioning_records (
                    id, label, source_type, operating_mode, is_simulated,
                    validation_status, positioning_tier, navic_verified,
                    latitude, longitude, utm_easting_m, utm_northing_m, utm_crs,
                    in_chennai_bounds, altitude_m, timestamp_utc, reported_accuracy_m,
                    hdop, constellations_json, provenance_reason, accuracy_note, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec_id,
                    record.label,
                    record.source_type,
                    record.operating_mode.value,
                    1 if record.is_simulated else 0,
                    record.validation_status,
                    record.positioning_tier.value,
                    1 if record.navic_verified else 0,
                    record.latitude,
                    record.longitude,
                    record.utm_easting_m,
                    record.utm_northing_m,
                    record.utm_crs,
                    None if record.in_chennai_bounds is None else (1 if record.in_chennai_bounds else 0),
                    record.altitude_m,
                    record.timestamp_utc,
                    record.reported_accuracy_m,
                    record.hdop,
                    json.dumps(record.constellations_detected),
                    record.provenance_reason,
                    record.accuracy_note,
                    created_at,
                ),
            )
            conn.commit()

        return record.model_copy(update={"id": rec_id, "created_at_utc": created_at})

    def list_positioning_records(
        self, mode: OperatingMode | None = None, limit: int = 100
    ) -> list[PositioningRecordResponse]:
        """List stored positioning records, optionally filtered by operating mode."""
        query = "SELECT * FROM positioning_records"
        params: list[object] = []
        if mode is not None:
            query += " WHERE operating_mode = ?"
            params.append(mode.value)
        query += " ORDER BY created_at_utc DESC LIMIT ?"
        params.append(limit)

        with self._connect_sqlite() as conn:
            rows = conn.execute(query, params).fetchall()

        results: list[PositioningRecordResponse] = []
        for row in rows:
            results.append(
                PositioningRecordResponse(
                    id=row["id"],
                    label=row["label"],
                    source_type=row["source_type"],
                    operating_mode=OperatingMode(row["operating_mode"]),
                    is_simulated=bool(row["is_simulated"]),
                    validation_status=row["validation_status"],
                    positioning_tier=PositioningTier(row["positioning_tier"]),
                    navic_verified=bool(row["navic_verified"]),
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                    utm_easting_m=row["utm_easting_m"],
                    utm_northing_m=row["utm_northing_m"],
                    utm_crs=row["utm_crs"],
                    in_chennai_bounds=(
                        None if row["in_chennai_bounds"] is None else bool(row["in_chennai_bounds"])
                    ),
                    altitude_m=row["altitude_m"],
                    timestamp_utc=row["timestamp_utc"],
                    reported_accuracy_m=row["reported_accuracy_m"],
                    hdop=row["hdop"],
                    constellations_detected=json.loads(row["constellations_json"]),
                    provenance_reason=row["provenance_reason"],
                    accuracy_note=row["accuracy_note"],
                    created_at_utc=row["created_at_utc"],
                )
            )
        return results

"""Persistence abstraction for ARAN AI.

Supports:
1. PostgreSQL (`DATABASE_URL` / `POSTGRES_URL`) for persistent production storage
   on Vercel Serverless Functions and Google Cloud Run.
2. Local SQLite (`local_storage/aran_local.db`) strictly when `app_env == "local"`.
3. Honest `unconfigured_ephemeral_blocked` mode when deployed in production/Vercel
   without a PostgreSQL connection string — never silently writing persistent
   records to ephemeral container filesystems.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.app.config import settings
from backend.app.schemas import OperatingMode, PositioningRecordResponse, PositioningTier


class PersistenceNotConfiguredError(RuntimeError):
    """Raised when a persistent write is attempted in production without a DB."""


class DatabaseStore:
    """Repository for application state, mode audit logs, and positioning records."""

    def __init__(self, database_url: str | None = None, app_env: str | None = None) -> None:
        self.app_env = app_env if app_env is not None else settings.app_env
        resolved_url = settings.database_url if database_url is None else database_url
        self.database_url = resolved_url.strip()
        if self.database_url.startswith("postgres://"):
            self.database_url = "postgresql://" + self.database_url[len("postgres://") :]

        self._sqlite_path: Path | None = None
        self._startup_utc = datetime.now(timezone.utc).isoformat()
        self.persistence_mode = "unconfigured_ephemeral_blocked"
        self.last_error: str | None = None

        if self.database_url.startswith("postgresql://"):
            self.persistence_mode = "postgres_persistent"
            try:
                self._init_postgres_schema()
            except Exception as exc:
                self.last_error = str(exc)
        elif self.database_url.startswith("sqlite:///"):
            if self.app_env == "production":
                raise RuntimeError(
                    "SQLite cannot be used in production/Vercel/Cloud Run. "
                    "Configure external PostgreSQL via DATABASE_URL."
                )
            self.persistence_mode = "local_sqlite"
            raw_path = self.database_url.replace("sqlite:///", "", 1)
            self._sqlite_path = Path(raw_path)
            self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_sqlite_schema()
        elif self.app_env != "production" and not settings.is_vercel:
            raise RuntimeError(
                f"Unsupported DATABASE_URL scheme '{self.database_url}'. "
                "Use postgresql://... or sqlite:///... for local dev."
            )

    @property
    def is_configured(self) -> bool:
        """Return True if a persistent or valid local database backend is configured."""
        return self.persistence_mode in ("postgres_persistent", "local_sqlite")

    @contextmanager
    def _connect_sqlite(self) -> Iterator[sqlite3.Connection]:
        if self._sqlite_path is None:
            raise PersistenceNotConfiguredError("SQLite path is not configured.")
        conn = sqlite3.connect(self._sqlite_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _connect_postgres(self) -> Iterator[Any]:
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(self.database_url, row_factory=dict_row, connect_timeout=5)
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

    def _init_postgres_schema(self) -> None:
        with self._connect_postgres() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_state (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS mode_audit_log (
                        id SERIAL PRIMARY KEY,
                        mode TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS positioning_records (
                        id TEXT PRIMARY KEY,
                        label TEXT NOT NULL,
                        source_type TEXT NOT NULL,
                        operating_mode TEXT NOT NULL,
                        is_simulated BOOLEAN NOT NULL,
                        validation_status TEXT NOT NULL,
                        positioning_tier TEXT NOT NULL,
                        navic_verified BOOLEAN NOT NULL,
                        latitude DOUBLE PRECISION,
                        longitude DOUBLE PRECISION,
                        utm_easting_m DOUBLE PRECISION,
                        utm_northing_m DOUBLE PRECISION,
                        utm_crs TEXT,
                        in_chennai_bounds BOOLEAN,
                        altitude_m DOUBLE PRECISION,
                        timestamp_utc TEXT,
                        reported_accuracy_m DOUBLE PRECISION,
                        hdop DOUBLE PRECISION,
                        constellations_json TEXT NOT NULL,
                        provenance_reason TEXT NOT NULL,
                        accuracy_note TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    )
                    """
                )
                cur.execute("SELECT value FROM app_state WHERE key = 'active_mode'")
                if cur.fetchone() is None:
                    now = datetime.now(timezone.utc).isoformat()
                    default_mode = settings.default_operating_mode
                    cur.execute(
                        "INSERT INTO app_state (key, value, updated_at_utc) VALUES (%s, %s, %s)",
                        ("active_mode", default_mode, now),
                    )
                    cur.execute(
                        "INSERT INTO mode_audit_log (mode, reason, created_at_utc) VALUES (%s, %s, %s)",
                        (default_mode, "Initial system startup default", now),
                    )
            conn.commit()

    def check_health(self) -> bool:
        """Verify database connectivity."""
        if self.persistence_mode == "unconfigured_ephemeral_blocked":
            return False
        try:
            if self.persistence_mode == "postgres_persistent":
                with self._connect_postgres() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT 1")
                        cur.fetchone()
                self.last_error = None
                return True
            if self._sqlite_path is not None:
                with self._connect_sqlite() as conn:
                    conn.execute("SELECT 1").fetchone()
                self.last_error = None
                return True
            return False
        except Exception as exc:
            self.last_error = str(exc)
            return False

    def get_active_mode(self) -> tuple[OperatingMode, str]:
        """Return `(OperatingMode, updated_at_utc)` or default read-only mode if unconfigured."""
        if self.persistence_mode == "unconfigured_ephemeral_blocked":
            return OperatingMode(settings.default_operating_mode), self._startup_utc

        if self.persistence_mode == "postgres_persistent":
            try:
                with self._connect_postgres() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT value, updated_at_utc FROM app_state WHERE key = 'active_mode'"
                        )
                        row = cur.fetchone()
                if row is None:
                    return OperatingMode(settings.default_operating_mode), self._startup_utc
                return OperatingMode(row["value"]), row["updated_at_utc"]
            except Exception:
                return OperatingMode(settings.default_operating_mode), self._startup_utc

        with self._connect_sqlite() as conn:
            row = conn.execute(
                "SELECT value, updated_at_utc FROM app_state WHERE key = 'active_mode'"
            ).fetchone()
        if row is None:
            return OperatingMode(settings.default_operating_mode), self._startup_utc
        return OperatingMode(row["value"]), row["updated_at_utc"]

    def set_active_mode(self, mode: OperatingMode, reason: str) -> str:
        """Persist a new active operating mode and record an audit trail entry."""
        if self.persistence_mode == "unconfigured_ephemeral_blocked":
            raise PersistenceNotConfiguredError(
                "Persistent PostgreSQL DATABASE_URL is not configured. "
                "Mode switches cannot be persisted on ephemeral serverless storage."
            )

        now = datetime.now(timezone.utc).isoformat()
        if self.persistence_mode == "postgres_persistent":
            with self._connect_postgres() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO app_state (key, value, updated_at_utc)
                        VALUES ('active_mode', %s, %s)
                        ON CONFLICT (key) DO UPDATE SET
                            value = EXCLUDED.value,
                            updated_at_utc = EXCLUDED.updated_at_utc
                        """,
                        (mode.value, now),
                    )
                    cur.execute(
                        "INSERT INTO mode_audit_log (mode, reason, created_at_utc) VALUES (%s, %s, %s)",
                        (mode.value, reason, now),
                    )
                conn.commit()
            return now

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
        if self.persistence_mode == "unconfigured_ephemeral_blocked":
            raise PersistenceNotConfiguredError(
                "Persistent PostgreSQL DATABASE_URL is not configured. "
                "Positioning records cannot be persisted to ephemeral serverless storage."
            )

        rec_id = record.id or f"pos-{uuid.uuid4().hex[:10]}"
        created_at = record.created_at_utc or datetime.now(timezone.utc).isoformat()

        if self.persistence_mode == "postgres_persistent":
            with self._connect_postgres() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO positioning_records (
                            id, label, source_type, operating_mode, is_simulated,
                            validation_status, positioning_tier, navic_verified,
                            latitude, longitude, utm_easting_m, utm_northing_m, utm_crs,
                            in_chennai_bounds, altitude_m, timestamp_utc, reported_accuracy_m,
                            hdop, constellations_json, provenance_reason, accuracy_note, created_at_utc
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            rec_id,
                            record.label,
                            record.source_type,
                            record.operating_mode.value,
                            record.is_simulated,
                            record.validation_status,
                            record.positioning_tier.value,
                            record.navic_verified,
                            record.latitude,
                            record.longitude,
                            record.utm_easting_m,
                            record.utm_northing_m,
                            record.utm_crs,
                            record.in_chennai_bounds,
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

    @staticmethod
    def _row_to_record(row: Any) -> PositioningRecordResponse:
        return PositioningRecordResponse(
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

    def list_positioning_records(
        self, mode: OperatingMode | None = None, limit: int = 100
    ) -> list[PositioningRecordResponse]:
        """List stored positioning records, optionally filtered by operating mode."""
        if self.persistence_mode == "unconfigured_ephemeral_blocked":
            return []

        if self.persistence_mode == "postgres_persistent":
            query = "SELECT * FROM positioning_records"
            params: list[object] = []
            if mode is not None:
                query += " WHERE operating_mode = %s"
                params.append(mode.value)
            query += " ORDER BY created_at_utc DESC LIMIT %s"
            params.append(limit)
            with self._connect_postgres() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params)
                    rows = cur.fetchall()
            return [self._row_to_record(row) for row in rows]

        query = "SELECT * FROM positioning_records"
        params = []
        if mode is not None:
            query += " WHERE operating_mode = ?"
            params.append(mode.value)
        query += " ORDER BY created_at_utc DESC LIMIT ?"
        params.append(limit)
        with self._connect_sqlite() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_record(row) for row in rows]

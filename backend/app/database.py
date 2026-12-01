"""SQLite database management, seeding, and 14-day rolling hot backups."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from .config import get_settings
from .crypto import clear_key_cache, is_encrypted_raw
from .models import Activity, AthleteProfile, Base, DailyReadiness, PlanLifeEvent, Shoe, StrengthLog, utc_now_iso

_ENGINE_CACHE: dict[Path, Engine] = {}

_SCHEMA_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "athlete_profiles": [
        ("treadmill_incline_pct", "REAL NOT NULL DEFAULT 1.0"),
        ("strength_equipment", "VARCHAR(24) NOT NULL DEFAULT 'dumbbells'"),
        ("sleep_target_hours", "REAL NOT NULL DEFAULT 7.5"),
        ("intervals_auto_pull_minutes", "INTEGER NOT NULL DEFAULT 60"),
        ("intervals_sync_days", "INTEGER NOT NULL DEFAULT 14"),
        ("ai_provider", "VARCHAR(24) NOT NULL DEFAULT 'gemini'"),
        ("ai_model", "VARCHAR(80) NOT NULL DEFAULT ''"),
        ("last_hae_webhook_at", "VARCHAR(64)"),
        ("last_intervals_sync_at", "VARCHAR(64)"),
        ("last_shortcut_sync_at", "VARCHAR(64)"),
    ],
    "daily_readiness": [
        ("sleep_score", "TEXT"),
        ("soreness_score", "TEXT"),
        ("energy_score", "TEXT"),
        ("notes", "TEXT NOT NULL DEFAULT ''"),
    ],
    "activities": [
        ("laps_json", "TEXT NOT NULL DEFAULT '[]'"),
    ],
}


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


def get_engine() -> Engine:
    """Return a SQLAlchemy Engine bound to the configured DATA_DIR database."""
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    db_path = settings.db_path

    engine = _ENGINE_CACHE.get(db_path)
    if engine is None:
        engine = create_engine(
            f"sqlite:///{db_path.as_posix()}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        event.listen(engine, "connect", _configure_sqlite_pragmas)
        _ENGINE_CACHE[db_path] = engine
    return engine


def dispose_engines() -> None:
    """Dispose all cached SQLAlchemy engines (critical for Windows temp dir cleanup)."""
    for engine in _ENGINE_CACHE.values():
        engine.dispose()
    _ENGINE_CACHE.clear()
    clear_key_cache()


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def ensure_schema_migrations(engine: Engine) -> None:
    """Safely apply additive columns to existing SQLite tables."""
    with engine.begin() as conn:
        for table_name, columns in _SCHEMA_MIGRATIONS.items():
            existing_rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if not existing_rows:
                continue
            existing_cols = {row[1] for row in existing_rows}
            for col_name, col_def in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


_ENCRYPTED_COLUMNS: list[tuple[type, str, str, list[str]]] = [
    (AthleteProfile, "athlete_profiles", "id", ["name", "max_hr", "resting_hr", "birth_year", "intervals_api_key"]),
    (PlanLifeEvent, "plan_life_events", "id", ["title", "notes"]),
    (
        Activity,
        "activities",
        "id",
        [
            "name",
            "duration_s",
            "distance_m",
            "avg_pace_sec_km",
            "avg_hr",
            "max_hr",
            "active_kcal",
            "elevation_gain_m",
            "avg_cadence",
            "splits_json",
            "laps_json",
            "hr_series_json",
            "training_load",
            "rpe",
            "feel",
            "soreness_score",
            "notes",
            "compliance_score",
            "pace_delta_pct",
            "ai_debrief",
        ],
    ),
    (
        DailyReadiness,
        "daily_readiness",
        "date",
        [
            "hrv_ms",
            "resting_hr",
            "sleep_hours",
            "sleep_score",
            "vo2_max",
            "body_weight_kg",
            "running_load",
            "cross_sport_load",
            "total_load",
            "acute_load",
            "chronic_load",
            "acwr",
            "readiness_score",
            "readiness_status",
            "soreness_score",
            "energy_score",
            "notes",
        ],
    ),
    (
        StrengthLog,
        "strength_logs",
        "id",
        ["duration_min", "rpe", "exercises_json", "notes"],
    ),
]


def encrypt_legacy_rows(engine: Engine) -> int:
    """Encrypt any legacy unencrypted rows in SQLite and VACUUM scrubbed pages."""
    migrated = 0
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with engine.connect() as raw_conn, session_factory() as db:
        for model_cls, table_name, pk_col, cols in _ENCRYPTED_COLUMNS:
            select_sql = text(f"SELECT {pk_col}, {', '.join(cols)} FROM {table_name}")
            rows = raw_conn.execute(select_sql).fetchall()
            dirty_pks: list[str] = []
            for row in rows:
                pk_val = row[0]
                if any(val is not None and not is_encrypted_raw(val) for val in row[1:]):
                    dirty_pks.append(pk_val)

            for pk_val in dirty_pks:
                obj = db.get(model_cls, pk_val)
                if obj is None:
                    continue
                for col in cols:
                    flag_modified(obj, col)
                migrated += 1

        if migrated > 0:
            db.commit()

    if migrated > 0:
        with engine.connect() as conn:
            conn.execution_options(isolation_level="AUTOCOMMIT").execute(text("VACUUM"))

    return migrated


def init_db() -> None:
    """Create tables if missing, apply migrations, seed defaults, and encrypt legacy rows."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)
    session_factory = get_session_factory()
    with session_factory() as db:
        seed_defaults(db)
    encrypt_legacy_rows(engine)


def seed_defaults(db: Session) -> None:
    """Populate initial AthleteProfile and default Running Shoe if absent."""
    settings = get_settings()
    now_iso = utc_now_iso()

    profile = db.get(AthleteProfile, "default")
    if profile is None:
        profile = AthleteProfile(
            id="default",
            name="Runner",
            unit_system="km",
            max_hr=190,
            resting_hr=56,
            current_vdot=42.0,
            vdot_source="default",
            easy_target_mode="pace_cap",
            treadmill_incline_pct=1.0,
            sleep_target_hours=7.5,
            intervals_athlete_id=settings.intervals_athlete_id,
            intervals_api_key=settings.intervals_api_key,
            intervals_auto_sync=bool(settings.intervals_api_key),
            intervals_auto_pull_minutes=60,
            intervals_sync_days=14,
            ai_provider=settings.ai_provider,
            ai_model=settings.ai_model,
            updated_at=now_iso,
        )
        db.add(profile)

    has_shoe = db.query(Shoe.id).first()
    if has_shoe is None:
        db.add(
            Shoe(
                id="shoe-daily-default",
                name="Daily Trainer",
                brand="Rotation",
                model="Primary Road Shoe",
                initial_km=0.0,
                logged_km=0.0,
                max_km=700.0,
                is_default=True,
                retired=False,
                created_at=now_iso,
                updated_at=now_iso,
            )
        )

    db.commit()


def backup_database(keep_last: int = 14) -> Path | None:
    """Create a hot SQLite online backup and prune backups older than `keep_last`."""
    settings = get_settings()
    db_path = settings.db_path
    if not db_path.exists():
        return None

    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    today_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    backup_path = settings.backups_dir / f"strideforge-{today_stamp}.db"

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(backup_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    backups = sorted(settings.backups_dir.glob("strideforge-*.db"))
    while len(backups) > keep_last:
        oldest = backups.pop(0)
        oldest.unlink(missing_ok=True)

    return backup_path

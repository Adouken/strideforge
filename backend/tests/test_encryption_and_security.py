"""Tests for AES-256-GCM health vault encryption, legacy migration, and login rate limiting."""

from __future__ import annotations

from datetime import date
import sqlite3

import pytest

from app.crypto import VaultDecryptionError, clear_key_cache, is_encrypted_raw
from app.database import dispose_engines, get_session_factory, init_db
from app.models import Activity, AthleteProfile, DailyReadiness, PlanLifeEvent, TrainingPlan, new_id


def test_health_data_is_encrypted_at_rest_in_sqlite(client, auth_headers, tmp_path):
    # Populate health, activity, intervals key, and life-event data via API & ORM
    resp_set = client.put(
        "/api/v1/settings",
        headers=auth_headers,
        json={"name": "Private Runner", "max_hr": 188, "resting_hr": 49, "intervals_api_key": "secret-icu-token"},
    )
    assert resp_set.status_code == 200
    assert resp_set.json()["encryption"]["algorithm"] == "AES-256-GCM"
    assert resp_set.json()["encryption"]["key_source"] == "HEALTH_ENCRYPTION_KEY"

    today_iso = date.today().isoformat()
    hae = client.post(
        "/api/v1/ingest/health-auto-export",
        headers=auth_headers,
        json={
            "data": {
                "workouts": [
                    {
                        "id": "enc-test-run",
                        "name": "Secret Tempo Run",
                        "start": f"{today_iso} 07:00:00 +0000",
                        "duration": 1800,
                        "distance": {"qty": 6.5, "units": "km"},
                        "avgHeartRate": {"qty": 164},
                    }
                ],
                "metrics": [
                    {"name": "heart_rate_variability", "data": [{"date": today_iso, "qty": 72.5}]},
                    {"name": "sleep_analysis", "data": [{"date": today_iso, "asleep": 450}]},
                    {"name": "body_mass", "data": [{"date": today_iso, "qty": 74.2}]},
                ],
            }
        },
    )
    assert hae.status_code == 200

    factory = get_session_factory()
    with factory() as db:
        plan = TrainingPlan(
            id=new_id("plan"),
            name="Test Plan",
            plan_type="race_10k",
            start_date=today_iso,
            end_date=today_iso,
        )
        db.add(plan)
        db.flush()
        db.add(
            PlanLifeEvent(
                id=new_id("evt"),
                plan_id=plan.id,
                event_type="illness_injury",
                title="Knee niggle",
                start_date=today_iso,
                end_date=today_iso,
                notes="Sore tendon",
            )
        )
        db.commit()

    # Inspect raw SQLite file directly without ORM decryptors
    db_file = tmp_path / "data" / "strideforge.db"
    conn = sqlite3.connect(str(db_file))
    try:
        prof_row = conn.execute(
            "SELECT name, max_hr, resting_hr, intervals_api_key FROM athlete_profiles WHERE id='default'"
        ).fetchone()
        assert all(is_encrypted_raw(col) for col in prof_row)
        assert "secret-icu-token" not in str(prof_row)
        assert "Private Runner" not in str(prof_row)

        act_row = conn.execute(
            "SELECT name, duration_s, distance_m, avg_hr FROM activities WHERE external_uid='enc-test-run'"
        ).fetchone()
        assert all(is_encrypted_raw(col) for col in act_row)
        assert "Secret Tempo Run" not in str(act_row)
        assert "164" not in str(act_row)

        ready_row = conn.execute(
            "SELECT hrv_ms, sleep_hours, body_weight_kg, readiness_score, readiness_status FROM daily_readiness WHERE date=?",
            (today_iso,),
        ).fetchone()
        assert all(is_encrypted_raw(col) for col in ready_row)
        assert "72.5" not in str(ready_row)

        evt_row = conn.execute("SELECT title, notes FROM plan_life_events").fetchone()
        assert all(is_encrypted_raw(col) for col in evt_row)
        assert "Knee niggle" not in str(evt_row)
    finally:
        conn.close()


def test_wrong_encryption_key_fails_cleanly(client, auth_headers, monkeypatch):
    client.put("/api/v1/settings", headers=auth_headers, json={"name": "Vault Owner", "max_hr": 185})

    monkeypatch.setenv("HEALTH_ENCRYPTION_KEY", "wrong-key-value")
    clear_key_cache()

    factory = get_session_factory()
    with factory() as db:
        with pytest.raises(VaultDecryptionError):
            _ = db.get(AthleteProfile, "default")


def test_legacy_plaintext_rows_auto_encrypted_on_init(client, tmp_path):
    db_file = tmp_path / "data" / "strideforge.db"
    dispose_engines()

    # Simulate legacy unencrypted values directly in SQLite
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute(
            "UPDATE athlete_profiles SET name=?, max_hr=?, resting_hr=?, intervals_api_key=? WHERE id='default'",
            ("Legacy Runner", "187", "51", "legacy-icu-secret"),
        )
        conn.execute(
            "INSERT INTO daily_readiness (date, hrv_ms, resting_hr, sleep_hours, running_load, cross_sport_load, total_load, acute_load, chronic_load, acwr, readiness_score, readiness_status, source, updated_at) "
            "VALUES ('2026-11-01', 64.5, 51.0, 7.5, 45.0, 0.0, 45.0, 45.0, 40.0, 1.12, 82.0, 'optimal', 'legacy', '2026-11-01T08:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    # Re-run init_db() -> should encrypt all legacy plaintext cells automatically
    init_db()

    conn = sqlite3.connect(str(db_file))
    try:
        prof_raw = conn.execute(
            "SELECT name, max_hr, intervals_api_key FROM athlete_profiles WHERE id='default'"
        ).fetchone()
        assert all(is_encrypted_raw(c) for c in prof_raw)

        ready_raw = conn.execute(
            "SELECT hrv_ms, sleep_hours, readiness_status FROM daily_readiness WHERE date='2026-11-01'"
        ).fetchone()
        assert all(is_encrypted_raw(c) for c in ready_raw)
    finally:
        conn.close()

    factory = get_session_factory()
    with factory() as db:
        prof = db.get(AthleteProfile, "default")
        assert prof.name == "Legacy Runner"
        assert prof.max_hr == 187
        assert prof.intervals_api_key == "legacy-icu-secret"
        ready = db.get(DailyReadiness, "2026-11-01")
        assert ready.hrv_ms == 64.5
        assert ready.sleep_hours == 7.5
        assert ready.readiness_status == "optimal"


def test_login_rate_limiting(client):
    for _ in range(5):
        resp = client.post("/api/v1/auth/login", json={"passphrase": "wrong-password"})
        assert resp.status_code == 401

    locked = client.post("/api/v1/auth/login", json={"passphrase": "stride-test-pass"})
    assert locked.status_code == 429

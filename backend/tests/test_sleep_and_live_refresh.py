"""Tests for sleep dashboard metrics, readiness breakdown, sleep debt guardrails & live state-version."""

from __future__ import annotations

from datetime import date, timedelta
import sqlite3

import httpx
import pytest

from app.crypto import is_encrypted_raw
from app.database import get_session_factory
from app.engines.intervals_icu import pull_from_intervals
from app.models import AthleteProfile


def test_sleep_target_readiness_breakdown_and_sleep_debt_guardrail(client, auth_headers):
    today = date.today()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()

    created = client.post(
        "/api/v1/plans",
        headers=auth_headers,
        json={"plan_type": "race_10k", "start_date": monday, "vdot": 42.0, "days_per_week": 4},
    )
    assert created.status_code == 201
    runs = [w for wk in created.json()["weeks"] for w in wk["workouts"] if w["category"] == "run"]
    qual_wo = next((w for w in runs if w["is_quality_session"] and w["scheduled_date"] >= today.isoformat()), None)
    assert qual_wo is not None
    if qual_wo["scheduled_date"] > (today + timedelta(days=2)).isoformat():
        resched = client.post(
            f"/api/v1/workouts/{qual_wo['id']}/reschedule",
            headers=auth_headers,
            json={"target_date": tomorrow_iso, "allow_swap": True},
        )
        assert resched.status_code == 200

    # Set athlete nightly sleep target to 8.0h
    upd = client.put("/api/v1/settings", headers=auth_headers, json={"sleep_target_hours": 8.0})
    assert upd.status_code == 200
    assert upd.json()["sleep_target_hours"] == 8.0

    # Log 3 consecutive short nights to accumulate sleep debt
    for days_ago, hrs in [(2, 6.0), (1, 6.2), (0, 5.8)]:
        d_iso = (today - timedelta(days=days_ago)).isoformat()
        payload = {"date": d_iso, "sleep_hours": hrs, "hrv_ms": 65.0, "resting_hr": 55.0}
        if days_ago == 0:
            payload["sleep_score"] = 55.0
        resp = client.post("/api/v1/health/checkin", headers=auth_headers, json=payload)
        assert resp.status_code == 200

    today_readiness = resp.json()["readiness"]
    breakdown = {item["factor"]: item for item in today_readiness["breakdown"]}
    assert "base" in breakdown
    assert "sleep" in breakdown and breakdown["sleep"]["delta"] < 0
    assert "sleep_debt" in breakdown and breakdown["sleep_debt"]["delta"] < 0
    assert "sleep_score" in breakdown and breakdown["sleep_score"]["delta"] == -4.0
    assert "resting_hr" in breakdown and "acwr" in breakdown

    # Fatigue guardrail triggers from 3-night sleep debt even without leg soreness
    props = client.get("/api/v1/adaptations", headers=auth_headers).json()
    assert any(
        p["proposal_type"] == "fatigue_adjust"
        and p["status"] == "pending"
        and "Poor sleep recovery" in p["summary"]
        for p in props
    )

    score_at_8h_goal = client.get("/api/v1/dashboard", headers=auth_headers).json()["readiness"]["readiness_score"]

    # Lowering target to 6.0h immediately recalculates readiness upward
    client.put("/api/v1/settings", headers=auth_headers, json={"sleep_target_hours": 6.0})
    score_at_6h_goal = client.get("/api/v1/dashboard", headers=auth_headers).json()["readiness"]["readiness_score"]
    assert score_at_6h_goal > score_at_8h_goal


@pytest.mark.anyio
async def test_intervals_sleep_score_encryption_and_analytics_summary(client, auth_headers, tmp_path):
    today_iso = date.today().isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/activities"):
            return httpx.Response(200, json=[])
        if request.method == "GET" and path.endswith("/wellness"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": today_iso,
                        "hrv": 71.0,
                        "restingHR": 51,
                        "sleepSecs": 28080,  # 7.8h
                        "sleepScore": 88.5,
                    }
                ],
            )
        return httpx.Response(404)

    factory = get_session_factory()
    with factory() as db:
        profile = db.get(AthleteProfile, "default")
        profile.intervals_athlete_id = "i444"
        profile.intervals_api_key = "fake-icu-key"
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pull_from_intervals(db, profile, client=mock_client)
        assert res["metrics_upserted"] == 1

    dash = client.get("/api/v1/dashboard", headers=auth_headers).json()
    ss = dash["sleep_summary"]
    assert ss["target_hours"] == 7.5
    assert ss["latest"]["sleep_hours"] == 7.8
    assert ss["latest"]["sleep_score"] == 88.5
    assert ss["avg_7d_hours"] == 7.8
    assert ss["sleep_debt_3d_hours"] == 0.0
    assert len(ss["series_14d"]) == 14
    assert ss["latest_biometrics"]["hrv_ms"] == 71.0

    analytics = client.get("/api/v1/analytics", headers=auth_headers).json()
    assert analytics["sleep_summary"]["latest"]["sleep_hours"] == 7.8
    assert any(item["factor"] == "sleep_score" and item["delta"] == 3.0 for item in analytics["readiness_breakdown"])

    conn = sqlite3.connect(str(tmp_path / "data" / "strideforge.db"))
    try:
        raw = conn.execute(
            "SELECT sleep_hours, sleep_score, hrv_ms FROM daily_readiness WHERE date=?",
            (today_iso,),
        ).fetchone()
        assert raw is not None
        assert all(is_encrypted_raw(c) for c in raw)
        assert "88.5" not in str(raw)
    finally:
        conn.close()


def test_shortcut_health_sync_parses_sleep_score(client, x_api_headers):
    res = client.post(
        "/api/v1/shortcuts/health-sync",
        headers=x_api_headers,
        json={"sleep_hours": "7h 45m", "sleep_score": "89 %", "hrv": "70 ms"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["readiness"]["sleep_hours"] == 7.75
    assert body["readiness"]["sleep_score"] == 89.0
    assert any(f["factor"] == "sleep_score" and f["delta"] == 3.0 for f in body["readiness"]["breakdown"])


def test_state_version_changes_on_mutations(client, auth_headers, x_api_headers):
    v1 = client.get("/api/v1/state-version", headers=auth_headers)
    assert v1.status_code == 200
    ver_a = v1.json()["version"]
    assert client.get("/api/v1/state-version", headers=auth_headers).json()["version"] == ver_a

    # Mutating sleep / health metrics alters version digest
    client.post("/api/v1/health/checkin", headers=auth_headers, json={"sleep_hours": 7.6})
    ver_b = client.get("/api/v1/state-version", headers=auth_headers).json()["version"]
    assert ver_b != ver_a

    # Logging a workout alters version digest again
    client.post(
        "/api/v1/shortcuts/log-workout",
        headers=x_api_headers,
        json={"sport_type": "padel", "duration_min": 60},
    )
    ver_c = client.get("/api/v1/state-version", headers=auth_headers).json()["version"]
    assert ver_c != ver_b

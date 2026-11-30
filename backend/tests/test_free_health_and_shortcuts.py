"""Tests for 100% free Apple Health check-in, Apple Shortcuts, Intervals.icu splits/HR & stale cleanup."""

from __future__ import annotations

from datetime import date, timedelta
import json
import sqlite3

import httpx
import pytest

from app.crypto import is_encrypted_raw
from app.database import get_session_factory
from app.engines.importers import parse_gpx_bytes
from app.engines.intervals_icu import pull_from_intervals, push_planned_workouts_to_intervals
from app.engines.plan_generator import generate_plan_bundle
from app.models import Activity, AthleteProfile, new_id, utc_now_iso


def test_health_checkin_encryption_and_fatigue_guardrail(client, auth_headers, tmp_path):
    # Create active plan and ensure a quality workout exists within today..today+2
    today = date.today()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()

    created = client.post(
        "/api/v1/plans",
        headers=auth_headers,
        json={"plan_type": "race_10k", "start_date": monday, "vdot": 42.0, "days_per_week": 4},
    )
    assert created.status_code == 201
    all_runs = [w for wk in created.json()["weeks"] for w in wk["workouts"] if w["category"] == "run"]
    qual_wo = next((w for w in all_runs if w["is_quality_session"] and w["scheduled_date"] >= today.isoformat()), None)
    assert qual_wo is not None
    if qual_wo["scheduled_date"] > (today + timedelta(days=2)).isoformat():
        resched = client.post(
            f"/api/v1/workouts/{qual_wo['id']}/reschedule",
            headers=auth_headers,
            json={"target_date": tomorrow_iso, "allow_swap": True},
        )
        assert resched.status_code == 200

    today_iso = today.isoformat()
    g0 = client.get(f"/api/v1/health/checkin?date={today_iso}", headers=auth_headers)
    assert g0.status_code == 200
    assert g0.json()["date"] == today_iso

    post_res = client.post(
        "/api/v1/health/checkin",
        headers=auth_headers,
        json={
            "date": today_iso,
            "hrv_ms": 71.5,
            "resting_hr": 51.0,
            "sleep_hours": 7.5,
            "body_weight_kg": 73.4,
            "soreness_score": 4,
            "energy_score": 2,
            "notes": "Heavy calves from yesterday",
        },
    )
    assert post_res.status_code == 200
    data = post_res.json()
    assert data["readiness"]["soreness_score"] == 4
    assert data["readiness"]["energy_score"] == 2
    assert data["readiness"]["hrv_ms"] == 71.5
    assert data["readiness"]["readiness_score"] < 80.0
    assert data["new_proposals"] >= 1

    props = client.get("/api/v1/adaptations", headers=auth_headers).json()
    assert any(
        p["proposal_type"] == "fatigue_adjust" and p["status"] == "pending" and "soreness (4/5)" in p["summary"]
        for p in props
    )

    # Verify encrypted columns directly in SQLite without ORM decryptors
    db_file = tmp_path / "data" / "strideforge.db"
    conn = sqlite3.connect(str(db_file))
    try:
        row = conn.execute(
            "SELECT hrv_ms, resting_hr, sleep_hours, body_weight_kg, soreness_score, energy_score, notes "
            "FROM daily_readiness WHERE date=?",
            (today_iso,),
        ).fetchone()
        assert row is not None
        assert all(is_encrypted_raw(col) for col in row)
        assert "Heavy calves" not in str(row)
        assert "73.4" not in str(row)
    finally:
        conn.close()


def test_shortcuts_health_sync_forgiving_parsing(client, x_api_headers):
    today_iso = date.today().isoformat()
    res = client.post(
        "/api/v1/shortcuts/health-sync",
        headers=x_api_headers,
        json={
            "date": today_iso,
            "hrv_ms": "68.4 ms",
            "resting_hr": "52 count/min",
            "sleep_hours": "450 min",
            "body_weight_kg": "165 lb",
            "vo2_max": "",
            "soreness": "1/5",
            "energy": "5",
            "notes": "   ",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["readiness"]["hrv_ms"] == 68.4
    assert body["readiness"]["resting_hr"] == 52.0
    assert body["readiness"]["sleep_hours"] == 7.5
    assert body["readiness"]["body_weight_kg"] == 74.8
    assert body["readiness"]["vo2_max"] is None
    assert body["readiness"]["soreness_score"] == 1
    assert body["readiness"]["energy_score"] == 5
    assert "hrv_ms" in body["updated_fields"]

    # Also test "7h 30m" sleep format and shortcut sync timestamp on profile
    res2 = client.post(
        "/api/v1/shortcuts/health-sync",
        headers=x_api_headers,
        json={"sleep": "7h 30m", "rhr": ""},
    )
    assert res2.status_code == 200
    assert res2.json()["readiness"]["sleep_hours"] == 7.5
    settings = client.get("/api/v1/settings", headers=x_api_headers).json()
    assert settings["last_shortcut_sync_at"] is not None


def test_shortcuts_log_workout_multisport_and_running(client, x_api_headers):
    # Cross-sport Padel session with H:MM:SS duration and unit-suffixed HR
    padel = client.post(
        "/api/v1/shortcuts/log-workout",
        headers=x_api_headers,
        json={
            "sport_type": "Padel",
            "name": "Evening Padel",
            "duration": "1:30:00",
            "avg_hr": "148 bpm",
            "rpe": 7,
            "feel": "good",
            "soreness": "2",
        },
    )
    assert padel.status_code == 200
    p_data = padel.json()
    assert p_data["sport_type"] == "padel"
    assert p_data["training_load"] > 40.0

    # Imperial running session with MM:SS duration and miles distance
    run = client.post(
        "/api/v1/shortcuts/log-workout",
        headers=x_api_headers,
        json={
            "sport_type": "Outdoor Run",
            "distance": "3.11 mi",
            "duration": "25:00",
            "avg_hr": "162",
            "is_indoor": "false",
        },
    )
    assert run.status_code == 200
    assert run.json()["sport_type"] == "running"

    acts = client.get("/api/v1/activities", headers=x_api_headers).json()
    padel_act = next(a for a in acts if a["id"] == p_data["activity_id"])
    run_act = next(a for a in acts if a["id"] == run.json()["activity_id"])
    assert padel_act["duration_s"] == 5400
    assert padel_act["is_running"] is False
    assert run_act["is_running"] is True
    assert 4990 <= run_act["distance_m"] <= 5020
    assert 295 <= run_act["avg_pace_sec_km"] <= 303

    # Missing/zero duration rejects cleanly with 400
    bad = client.post(
        "/api/v1/shortcuts/log-workout",
        headers=x_api_headers,
        json={"sport_type": "running", "duration": ""},
    )
    assert bad.status_code == 400


def test_shortcuts_sync_now_endpoint(client, x_api_headers, monkeypatch):
    # Requires Intervals key first
    unconf = client.post("/api/v1/shortcuts/sync-now", headers=x_api_headers)
    assert unconf.status_code == 400

    client.put(
        "/api/v1/settings",
        headers=x_api_headers,
        json={"intervals_athlete_id": "i123", "intervals_api_key": "fake-key", "intervals_auto_pull_minutes": 30},
    )
    assert client.get("/api/v1/settings", headers=x_api_headers).json()["intervals_auto_pull_minutes"] == 30

    async def fake_pull(db, profile, lookback_days=14):
        return {"configured": True, "activities_created": 2, "workouts_matched": 1}

    async def fake_push(db, profile):
        return {"configured": True, "pushed": 3, "skipped_deleted": 0, "stale_deleted": 1}

    monkeypatch.setattr("app.routers.integrations.pull_from_intervals", fake_pull)
    monkeypatch.setattr("app.routers.integrations.push_planned_workouts_to_intervals", fake_push)

    sync_res = client.post("/api/v1/shortcuts/sync-now", headers=x_api_headers)
    assert sync_res.status_code == 200
    assert sync_res.json()["message"] == "Pulled 2 new (1 matched) · Pushed 3 workouts"


@pytest.mark.anyio
async def test_intervals_stale_cleanup_and_splits_hr_pull(db_session, tmp_path):
    profile = db_session.get(AthleteProfile, "default")
    profile.intervals_athlete_id = "i999"
    profile.intervals_api_key = "secret-icu-key"
    profile.intervals_auto_sync = True

    monday = date.today() - timedelta(days=date.today().weekday())
    plan, weeks, workouts = generate_plan_bundle(profile, plan_type="race_5k", start_date_str=monday.isoformat(), weeks=6)
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    pushed_ext_ids: list[str] = []
    deleted_event_ids: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and "/events/bulk" in path:
            body = json.loads(request.content.decode("utf-8"))
            pushed_ext_ids.extend(item["external_id"] for item in body)
            return httpx.Response(
                200,
                json=[{"id": 500 + i, "external_id": item["external_id"]} for i, item in enumerate(body)],
            )
        if request.method == "GET" and path.endswith("/events"):
            return httpx.Response(
                200,
                json=[
                    {"id": 500, "external_id": pushed_ext_ids[0] if pushed_ext_ids else "strideforge-wo-x"},
                    {"id": 901, "external_id": "strideforge-wo-archived-999"},
                    {"id": 777, "external_id": ""},
                ],
            )
        if request.method == "DELETE" and "/events/" in path:
            deleted_event_ids.append(path.rsplit("/", 1)[-1])
            return httpx.Response(200)
        if request.method == "GET" and path.endswith("/activities"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "strava-stub",
                        "type": "Run",
                        "name": "Restricted",
                        "moving_time": 0,
                        "distance": 0,
                    },
                    {
                        "id": "watch-int-88",
                        "type": "Run",
                        "name": "Watch Threshold Intervals",
                        "start_date_local": f"{date.today().isoformat()}T07:15:00",
                        "moving_time": 2400,
                        "elapsed_time": 2460,
                        "distance": 8200,
                        "average_heartrate": 161,
                        "max_heartrate": 183,
                        "calories": 540,
                        "total_elevation_gain": 42,
                        "average_cadence": 88,
                    },
                ],
            )
        if request.method == "GET" and path.endswith("/activity/watch-int-88/intervals"):
            return httpx.Response(
                200,
                json=[
                    {"type": "WARMUP", "distance": 2000, "moving_time": 660, "average_heartrate": 142},
                    {"type": "WORK", "label": "Rep 1", "distance": 1000, "moving_time": 235, "average_heartrate": 174},
                    {"type": "RECOVERY", "distance": 200, "moving_time": 90, "average_heartrate": 148},
                ],
            )
        if request.method == "GET" and path.endswith("/activity/watch-int-88/streams.json"):
            return httpx.Response(
                200,
                json=[{"type": "heartrate", "data": [125, 140, 158, 174, 181]}],
            )
        if request.method == "GET" and path.endswith("/wellness"):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_client:
        push_res = await push_planned_workouts_to_intervals(db_session, profile, client=mock_client)
        assert push_res["stale_deleted"] == 1
        assert deleted_event_ids == ["901"]

        pull_res = await pull_from_intervals(db_session, profile, client=mock_client)
        assert pull_res["activities_created"] == 1

    act = db_session.query(Activity).filter(Activity.external_uid == "icu-watch-int-88").one()
    splits = json.loads(act.splits_json)
    hr_series = json.loads(act.hr_series_json)
    assert len(splits) == 3
    assert splits[1]["label"] == "Rep 1"
    assert splits[1]["pace_sec_km"] == 235.0
    assert splits[1]["avg_hr"] == 174.0
    assert hr_series == [125.0, 140.0, 158.0, 174.0, 181.0]
    assert act.max_hr == 183.0

    # Confirm splits and HR stream are encrypted at rest inside SQLite
    conn = sqlite3.connect(str(tmp_path / "data" / "strideforge.db"))
    try:
        raw_cols = conn.execute(
            "SELECT splits_json, hr_series_json FROM activities WHERE external_uid='icu-watch-int-88'"
        ).fetchone()
        assert all(is_encrypted_raw(c) for c in raw_cols)
        assert "Rep 1" not in str(raw_cols)
    finally:
        conn.close()


@pytest.mark.anyio
async def test_intervals_km_splits_hr_per_km_and_activity_detail_api(client, auth_headers, tmp_path):
    today_iso = date.today().isoformat()
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    created = client.post(
        "/api/v1/plans",
        headers=auth_headers,
        json={"plan_type": "race_5k", "start_date": monday, "vdot": 42.0, "days_per_week": 4},
    )
    assert created.status_code == 201

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/activities"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "stream-run-1",
                        "type": "Run",
                        "name": "Morning 3.4K Progressive",
                        "start_date_local": f"{today_iso}T07:30:00",
                        "moving_time": 972,
                        "elapsed_time": 1002,
                        "distance": 3400,
                        "average_heartrate": 157,
                        "max_heartrate": 178,
                        "calories": 245,
                        "total_elevation_gain": 21,
                        "average_cadence": 88,
                    }
                ],
            )
        if request.method == "GET" and path.endswith("/activity/stream-run-1/streams.json"):
            return httpx.Response(
                200,
                json=[
                    {"type": "time", "data": [0, 150, 300, 330, 470, 610, 750, 890, 1002]},
                    {"type": "distance", "data": [0, 500, 1000, 1000, 1500, 2000, 2500, 3000, 3400]},
                    {"type": "heartrate", "data": [132, 140, 148, 120, 152, 158, 165, 171, 178]},
                    {"type": "altitude", "data": [10.0, 14.0, 18.0, 18.0, 20.0, 16.0, 22.0, 25.0, 25.0]},
                    {"type": "cadence", "data": [84, 85, 86, 0, 88, 89, 90, 91, 92]},
                ],
            )
        if request.method == "GET" and path.endswith("/activity/stream-run-1/intervals"):
            return httpx.Response(
                200,
                json=[
                    {"type": "WARMUP", "distance": 1000, "moving_time": 300, "average_heartrate": 140},
                    {"type": "WORK", "label": "Tempo Block", "distance": 2400, "moving_time": 672, "average_heartrate": 165},
                ],
            )
        if request.method == "GET" and path.endswith("/wellness"):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    factory = get_session_factory()
    with factory() as db:
        profile = db.get(AthleteProfile, "default")
        profile.intervals_athlete_id = "i777"
        profile.intervals_api_key = "fake-icu-key"
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_client:
            pull_res = await pull_from_intervals(db, profile, client=mock_client)
        assert pull_res["activities_created"] == 1
        act = db.query(Activity).filter(Activity.external_uid == "icu-stream-run-1").one()
        act_id = act.id

    detail = client.get(f"/api/v1/activities/{act_id}", headers=auth_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["splits"]) == 4
    assert body["splits"][0]["label"] == "Km 1"
    assert body["splits"][0]["duration_s"] == 300.0
    assert body["splits"][0]["avg_hr"] == 140.0
    # Stationary 30s stop at 1000m (HR 120) must be excluded from Km 2
    assert body["splits"][1]["label"] == "Km 2"
    assert body["splits"][1]["duration_s"] == 280.0
    assert body["splits"][1]["avg_hr"] == 155.0
    assert body["splits"][3]["label"] == "Km 4 (0.40k)"
    assert body["splits"][3]["avg_hr"] == 178.0
    assert body["avg_cadence"] == 176.0
    assert len(body["laps"]) == 2
    assert body["laps"][1]["label"] == "Tempo Block"
    assert len(body["hr_zones_breakdown"]) == 5
    assert round(sum(z["pct"] for z in body["hr_zones_breakdown"]), 0) == 100.0

    conn = sqlite3.connect(str(tmp_path / "data" / "strideforge.db"))
    try:
        raw_cols = conn.execute(
            "SELECT splits_json, laps_json, hr_series_json FROM activities WHERE external_uid='icu-stream-run-1'"
        ).fetchone()
        assert all(is_encrypted_raw(c) for c in raw_cols)
        assert "Tempo Block" not in str(raw_cols)
    finally:
        conn.close()


def test_refresh_activity_telemetry_backfills_existing_icu_run(client, auth_headers, monkeypatch):
    client.put(
        "/api/v1/settings",
        headers=auth_headers,
        json={"intervals_athlete_id": "i555", "intervals_api_key": "valid-icu-key"},
    )
    now_iso = utc_now_iso()
    today_iso = date.today().isoformat()
    factory = get_session_factory()
    with factory() as db:
        icu_act = Activity(
            id=new_id("act"),
            external_uid="icu-legacy-55",
            source="intervals_icu",
            sport_type="running",
            is_running=True,
            name="Old Synced Run",
            start_time=now_iso,
            local_date=today_iso,
            duration_s=620,
            distance_m=2100.0,
            avg_pace_sec_km=295.2,
            splits_json="[]",
            laps_json="[]",
            hr_series_json="[]",
            created_at=now_iso,
            updated_at=now_iso,
        )
        man_act = Activity(
            id=new_id("act"),
            external_uid="manual-only-1",
            source="manual",
            sport_type="running",
            is_running=True,
            name="Manual Run",
            start_time=now_iso,
            local_date=today_iso,
            duration_s=1500,
            distance_m=5000.0,
            avg_pace_sec_km=300.0,
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add_all([icu_act, man_act])
        db.commit()
        icu_id, man_id = icu_act.id, man_act.id

    assert client.post(f"/api/v1/activities/{man_id}/refresh-telemetry", headers=auth_headers).status_code == 400

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/activity/legacy-55/streams.json"):
            return httpx.Response(
                200,
                json=[
                    {"type": "time", "data": [0, 290, 585, 620]},
                    {"type": "distance", "data": [0, 1000, 2000, 2100]},
                    {"type": "heartrate", "data": [138, 150, 162, 168]},
                ],
            )
        if path.endswith("/activity/legacy-55/intervals"):
            return httpx.Response(200, json=[])
        if path.endswith("/activity/legacy-55"):
            return httpx.Response(200, json={"average_heartrate": 154, "max_heartrate": 168, "average_cadence": 86})
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.engines.intervals_icu.httpx.AsyncClient",
        lambda *args, **kwargs: real_async_client(transport=httpx.MockTransport(handler)),
    )

    refreshed = client.post(f"/api/v1/activities/{icu_id}/refresh-telemetry", headers=auth_headers)
    assert refreshed.status_code == 200
    rdata = refreshed.json()
    assert len(rdata["splits"]) == 3
    assert rdata["splits"][0]["label"] == "Km 1"
    assert rdata["splits"][0]["avg_hr"] == 144.0
    assert rdata["avg_hr"] == 154.0
    assert rdata["avg_cadence"] == 172.0
    assert len(rdata["hr_zones_breakdown"]) == 5


def test_gpx_splits_include_hr_and_labels():
    today_iso = date.today().isoformat()
    gpx = f"""<?xml version="1.0" encoding="UTF-8"?>
    <gpx version="1.1" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">
      <trk><name>GPX HR Run</name><trkseg>
        <trkpt lat="50.9097" lon="-1.4044"><ele>10</ele><time>{today_iso}T07:00:00Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>138</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
        <trkpt lat="50.9197" lon="-1.4044"><ele>22</ele><time>{today_iso}T07:05:10Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>156</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
        <trkpt lat="50.9235" lon="-1.4044"><ele>25</ele><time>{today_iso}T07:07:20Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>164</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
      </trkseg></trk>
    </gpx>""".encode("utf-8")

    acts = parse_gpx_bytes(gpx, "hr_run.gpx")
    assert len(acts) == 1
    splits = acts[0]["splits"]
    assert len(splits) >= 2
    assert splits[0]["label"] == "Km 1"
    assert splits[0]["kind"] == "km"
    assert splits[0]["avg_hr"] == 147.0
    assert splits[0]["elev_gain_m"] == 12.0

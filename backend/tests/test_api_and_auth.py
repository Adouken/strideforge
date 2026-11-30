"""End-to-end FastAPI API, auth, onboarding, adaptation, FIT download, and PWA shell tests."""

from __future__ import annotations

from datetime import date, timedelta


def test_auth_and_end_to_end_athlete_flow(client, auth_headers, x_api_headers):
    # 1) Health & auth guard
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["service"] == "strideforge"

    assert client.get("/api/v1/dashboard").status_code == 401
    assert client.get("/api/v1/dashboard", headers=x_api_headers).status_code == 200
    assert client.get("/api/v1/dashboard", headers=auth_headers).status_code == 200

    # Cookie passphrase login
    bad = client.post("/api/v1/auth/login", json={"passphrase": "wrong"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/auth/login", json={"passphrase": "stride-test-pass"})
    assert ok.status_code == 200
    assert client.get("/api/v1/dashboard").status_code == 200

    # 2) Preview & create plan (including Goal Race Time 25:00 5K round-trip)
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    preview = client.post(
        "/api/v1/plans/preview",
        json={"plan_type": "race_5k", "start_date": monday, "vdot": 36.0, "target_time_s": 1500},
    )
    assert preview.status_code == 200
    assert preview.json()["total_weeks"] == 8
    assert preview.json()["goal_summary"]["target_time_s"] == 1500
    assert preview.json()["goal_summary"]["goal_pace_sec_km"] == 300

    created = client.post(
        "/api/v1/plans",
        json={
            "plan_type": "race_5k",
            "start_date": monday,
            "vdot": 36.0,
            "target_time_s": 1500,
            "days_per_week": 4,
        },
    )
    assert created.status_code == 201
    plan_data = created.json()
    assert plan_data["plan_type"] == "race_5k"
    assert plan_data["goal_summary"]["target_time_s"] == 1500

    patched = client.patch(f"/api/v1/plans/{plan_data['id']}", json={"target_time_s": 1470})
    assert patched.status_code == 200
    assert patched.json()["goal_summary"]["target_time_s"] == 1470

    first_run = next(w for wk in patched.json()["weeks"] for w in wk["workouts"] if w["category"] == "run")

    # 3) Watch card & .FIT workout export
    wc = client.get(f"/api/v1/workouts/{first_run['id']}/watch-card")
    assert wc.status_code == 200
    assert "intervals_dsl" in wc.json()

    fit_dl = client.get(f"/api/v1/workouts/{first_run['id']}/export.fit")
    assert fit_dl.status_code == 200
    assert fit_dl.content[8:12] == b".FIT"

    # 4) Ingest Health Auto Export webhook with X-API-Key
    today_iso = date.today().isoformat()
    hae = client.post(
        "/api/v1/ingest/health-auto-export",
        headers=x_api_headers,
        json={
            "data": {
                "workouts": [
                    {
                        "id": "e2e-run-1",
                        "name": "Outdoor Run",
                        "start": f"{today_iso} 08:00:00 +0000",
                        "duration": 1800,
                        "distance": {"qty": 6.0, "units": "km"},
                        "avgHeartRate": {"qty": 152},
                    }
                ],
                "metrics": [{"name": "heart_rate_variability", "data": [{"date": today_iso, "qty": 65.0}]}],
            }
        },
    )
    assert hae.status_code == 200
    assert hae.json()["activities_created"] == 1

    # 5) Shortcut quick-log + Scriptable widget summary + Unit toggle
    sc = client.post(
        "/api/v1/shortcuts/log-run",
        headers=auth_headers,
        json={"distance_km": 5.0, "duration_min": 24.0, "rpe": 6},
    )
    assert sc.status_code == 200
    assert "Logged 5.00 km" in sc.json()["message"]

    ws = client.get("/api/v1/widget-summary", headers=auth_headers)
    assert ws.status_code == 200
    assert ws.json()["weekly_done_dist"] >= 11.0

    # Switch to miles and check widget reflects imperial unit
    upd = client.put("/api/v1/settings", json={"unit_system": "mi"})
    assert upd.status_code == 200
    assert client.get("/api/v1/widget-summary", headers=auth_headers).json()["unit_system"] == "mi"


def test_pwa_shell_and_no_cache_headers(client):
    idx = client.get("/")
    assert idx.status_code == 200
    assert "StrideForge" in idx.text
    assert "no-store" in idx.headers.get("cache-control", "")

    for asset in ("/styles.css", "/manifest.json", "/sw.js", "/js/app.js", "/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
        resp = client.get(asset)
        assert resp.status_code == 200, f"Asset failed: {asset}"

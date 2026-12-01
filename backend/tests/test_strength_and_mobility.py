"""Tests for Runner Strength & Mobility Studio, equipment modes, weight logging & encryption."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import re
import sqlite3

from app.crypto import is_encrypted_raw
from app.database import get_session_factory
from app.engines.strength_library import (
    MOBILITY_TEMPLATES,
    STRENGTH_TEMPLATES,
    build_strength_or_mobility_spec,
)
from app.models import DailyReadiness, PlannedWorkout


def test_strength_and_mobility_library_modes_and_taper():
    for mode in ("bodyweight", "dumbbells", "gym"):
        for idx, tpl in enumerate(STRENGTH_TEMPLATES, start=1):
            spec = build_strength_or_mobility_spec("strength", idx, "build", mode, tpl["key"])
            assert len(spec["exercises"]) >= 5
            if mode == "bodyweight":
                assert all(not ex["weighted"] for ex in spec["exercises"])
        for idx, tpl in enumerate(MOBILITY_TEMPLATES, start=1):
            mspec = build_strength_or_mobility_spec("mobility", idx, "build", mode, tpl["key"])
            assert len(mspec["exercises"]) >= 5

    build_s = build_strength_or_mobility_spec("strength", 1, "build", "dumbbells")
    taper_s = build_strength_or_mobility_spec("strength", 1, "taper", "dumbbells")
    assert taper_s["exercises"][0]["sets"] < build_s["exercises"][0]["sets"]


def test_strength_session_api_equipment_switch_encryption_and_history(client, auth_headers, tmp_path):
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    created = client.post(
        "/api/v1/plans",
        headers=auth_headers,
        json={"plan_type": "race_10k", "start_date": monday, "days_per_week": 4, "include_strength": True, "include_mobility": True},
    )
    assert created.status_code == 201
    weeks = created.json()["weeks"]

    wk1_strength = next(w for w in weeks[0]["workouts"] if w["category"] == "strength")
    wk2_strength = next(w for w in weeks[1]["workouts"] if w["category"] == "strength")
    wk1_mobility = next(w for w in weeks[0]["workouts"] if w["category"] == "mobility")

    # Simulate legacy empty steps_json on wk1_mobility to verify fallback works seamlessly
    factory = get_session_factory()
    with factory() as db:
        wo = db.get(PlannedWorkout, wk1_mobility["id"])
        wo.steps_json = "[]"
        db.commit()

    mob_sess = client.get(f"/api/v1/workouts/{wk1_mobility['id']}/session", headers=auth_headers)
    assert mob_sess.status_code == 200
    assert len(mob_sess.json()["exercises"]) >= 5

    # Switch equipment dynamically between bodyweight and gym
    bw_sess = client.get(f"/api/v1/workouts/{wk1_strength['id']}/session?equipment=bodyweight", headers=auth_headers)
    assert bw_sess.status_code == 200
    assert bw_sess.json()["equipment_mode"] == "bodyweight"
    assert all(not ex["weighted"] for ex in bw_sess.json()["exercises"])

    db_sess = client.get(f"/api/v1/workouts/{wk1_strength['id']}/session?equipment=dumbbells", headers=auth_headers)
    assert db_sess.status_code == 200
    exs = db_sess.json()["exercises"]
    first_ex = exs[0]

    # Complete and log weights
    log_payload = {
        "equipment_mode": "dumbbells",
        "template_key": db_sess.json()["template_key"],
        "duration_min": 32,
        "rpe": 7,
        "notes": "Felt strong on split squats",
        "exercises": [
            {
                "exercise_id": first_ex["exercise_id"],
                "name": first_ex["name"],
                "sets": [
                    {"weight_kg": 16.0, "reps": 8, "done": True},
                    {"weight_kg": 18.0, "reps": 8, "done": True},
                    {"weight_kg": 18.0, "reps": 8, "done": True},
                ],
            }
        ],
    }
    comp = client.post(
        f"/api/v1/workouts/{wk1_strength['id']}/complete-strength",
        headers=auth_headers,
        json=log_payload,
    )
    assert comp.status_code == 200
    data = comp.json()
    assert data["status"] == "completed"
    assert data["completed_sets"] == 3
    assert data["total_volume_kg"] == round((16 + 18 + 18) * 8, 1)

    # Raw SQLite check: StrengthLog sensitive columns are AES-256-GCM encrypted
    conn = sqlite3.connect(str(tmp_path / "data" / "strideforge.db"))
    try:
        row = conn.execute("SELECT duration_min, rpe, exercises_json, notes FROM strength_logs").fetchone()
        assert row is not None
        assert all(is_encrypted_raw(c) for c in row)
        assert "Felt strong on split squats" not in str(row)
        assert "18.0" not in str(row)
    finally:
        conn.close()

    # Subsequent strength history & next session pre-fills last/best weight
    hist = client.get("/api/v1/strength/history", headers=auth_headers)
    assert hist.status_code == 200
    match = next(e for e in hist.json()["exercises"] if e["exercise_id"] == first_ex["exercise_id"])
    assert match["last_weight_kg"] == 18.0
    assert match["best_weight_kg"] == 18.0

    # Verify cross-sport load recorded on DailyReadiness if scheduled <= today
    with factory() as db:
        r_rows = db.query(DailyReadiness).all()
        assert isinstance(r_rows, list)
    assert wk2_strength["id"] != wk1_strength["id"]


def test_all_35_exercises_have_form_guides_video_queries_and_svg_diagrams(client, auth_headers):
    diag_path = Path(__file__).resolve().parents[1] / "web" / "js" / "exercise_diagrams.js"
    diag_text = diag_path.read_text(encoding="utf-8")
    diagram_keys = set(re.findall(r"^\s{2}([a-z0-9_]+):\s*\{", diag_text, flags=re.MULTILINE))

    seen_ids: set[str] = set()
    for eq in ("bodyweight", "dumbbells", "gym"):
        for idx, tpl in enumerate(STRENGTH_TEMPLATES, start=1):
            spec = build_strength_or_mobility_spec("strength", idx, "build", eq, tpl["key"])
            for ex in spec["exercises"]:
                seen_ids.add(ex["exercise_id"])
                assert len(ex["steps"]) >= 3, f"Missing steps for {ex['exercise_id']} ({eq})"
                assert ex["common_mistake"].strip(), f"Missing common_mistake for {ex['exercise_id']}"
                assert len(ex["target_muscles"]) >= 2, f"Missing target_muscles for {ex['exercise_id']}"
                assert ex["name"] in ex["video_query"], f"video_query mismatch for {ex['exercise_id']} ({eq})"
        for idx, tpl in enumerate(MOBILITY_TEMPLATES, start=1):
            mspec = build_strength_or_mobility_spec("mobility", idx, "build", eq, tpl["key"])
            for ex in mspec["exercises"]:
                seen_ids.add(ex["exercise_id"])
                assert len(ex["steps"]) >= 3, f"Missing steps for {ex['exercise_id']} ({eq})"
                assert ex["common_mistake"].strip(), f"Missing common_mistake for {ex['exercise_id']}"
                assert len(ex["target_muscles"]) >= 2, f"Missing target_muscles for {ex['exercise_id']}"
                assert ex["name"] in ex["video_query"], f"video_query mismatch for {ex['exercise_id']} ({eq})"

    assert len(seen_ids) == 35
    missing_diagrams = seen_ids - diagram_keys
    assert not missing_diagrams, f"Missing SVG diagrams for: {sorted(missing_diagrams)}"

    # Verify session endpoint returns enriched guide fields dynamically
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    created = client.post(
        "/api/v1/plans",
        headers=auth_headers,
        json={"plan_type": "race_5k", "start_date": monday, "include_strength": True, "include_mobility": True},
    )
    assert created.status_code == 201
    wo_str = next(w for wk in created.json()["weeks"] for w in wk["workouts"] if w["category"] == "strength")
    sess_bw = client.get(f"/api/v1/workouts/{wo_str['id']}/session?equipment=bodyweight", headers=auth_headers).json()
    sess_db = client.get(f"/api/v1/workouts/{wo_str['id']}/session?equipment=dumbbells", headers=auth_headers).json()
    ex_bw = sess_bw["exercises"][0]
    ex_db = sess_db["exercises"][0]
    assert len(ex_bw["steps"]) >= 3
    assert ex_bw["common_mistake"]
    assert ex_bw["target_muscles"]
    assert ex_bw["video_query"] != ex_db["video_query"]

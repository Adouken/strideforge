"""Tests for busy-day smart rescheduling, week-picker options, cascades, and Intervals auto-sync."""

from __future__ import annotations

from datetime import date, timedelta

from app.engines.plan_generator import generate_plan_bundle
from app.models import AthleteProfile, PlanWeek, PlannedWorkout


def _future_monday() -> date:
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7
    return today + timedelta(days=days_ahead or 7)


def _seed_plan(
    db_session,
    *,
    days_per_week: int = 4,
    available_weekdays: list[int] | None = None,
    long_run_weekday: int = 6,
    include_strength: bool = True,
    include_mobility: bool = True,
    start_monday: date | None = None,
    weeks_count: int = 8,
):
    profile = db_session.get(AthleteProfile, "default")
    start_d = start_monday or _future_monday()
    weekdays = available_weekdays if available_weekdays is not None else [0, 2, 4, 6]
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_10k",
        start_date_str=start_d.isoformat(),
        weeks=weeks_count,
        days_per_week=days_per_week,
        available_weekdays=weekdays,
        long_run_weekday=long_run_weekday,
        include_strength=include_strength,
        include_mobility=include_mobility,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()
    return profile, plan, weeks, workouts


def test_reschedule_options_returns_two_weeks_companions_and_auto_shuffle(client, auth_headers, db_session):
    _profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=4,
        available_weekdays=[0, 2, 4, 6],
        long_run_weekday=6,
        include_strength=True,
        include_mobility=True,
    )
    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category in {"run", "race"}],
        key=lambda w: w.scheduled_date,
    )
    target_run = wk1_runs[0]

    # Ensure a companion strength session shares target_run.scheduled_date
    comp = PlannedWorkout(
        id="wo_comp_test",
        plan_id=target_run.plan_id,
        week_id=target_run.week_id,
        scheduled_date=target_run.scheduled_date,
        category="strength",
        workout_type="strength",
        title="Runner Strength & Stability",
        subtitle="25 min · Glutes & Core",
        description="Companion session",
        planned_distance_km=0.0,
        planned_duration_min=25,
        is_quality_session=False,
        status="scheduled",
    )
    db_session.add(comp)
    db_session.commit()

    resp = client.get(f"/api/v1/workouts/{target_run.id}/reschedule-options", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["workout"]["id"] == target_run.id
    assert len(data["this_week"]["days"]) == 7
    assert len(data["next_week"]["days"]) == 7
    assert any(d["date"] == target_run.scheduled_date and d["status_tag"] == "current" for d in data["this_week"]["days"])
    assert any(c["id"] == comp.id for c in data["companion_sessions"])
    rec = data["recommended_auto_shuffle"]
    assert rec["mode"] == "auto_shuffle"
    assert rec["target_date"] != target_run.scheduled_date
    assert rec["busy_day_kept_free"] is True


def test_preview_is_read_only_and_smart_busy_cascades_occupied_day_keeping_busy_day_free(
    client, auth_headers, db_session
):
    _profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=4,
        available_weekdays=[0, 2, 4, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
    )
    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category in {"run", "race"}],
        key=lambda w: w.scheduled_date,
    )
    busy_run = wk1_runs[0]       # Monday
    occupied_run = wk1_runs[1]   # Wednesday
    orig_busy_date = busy_run.scheduled_date
    orig_occupied_date = occupied_run.scheduled_date

    # Preview moving Monday -> Wednesday (already occupied) in smart_busy mode
    prev = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule/preview",
        headers=auth_headers,
        json={"target_date": orig_occupied_date, "mode": "smart_busy"},
    )
    assert prev.status_code == 200
    p_data = prev.json()
    assert p_data["requires_resolution"] is False
    assert p_data["busy_day_kept_free"] is True
    actions_by_id = {m["workout_id"]: m for m in p_data["moves"]}
    assert actions_by_id[busy_run.id]["to_date"] == orig_occupied_date
    assert actions_by_id[occupied_run.id]["action"] == "cascade"
    assert actions_by_id[occupied_run.id]["to_date"] != orig_busy_date

    # Verify DB is untouched after preview
    db_session.expire_all()
    assert db_session.get(PlannedWorkout, busy_run.id).scheduled_date == orig_busy_date
    assert db_session.get(PlannedWorkout, occupied_run.id).scheduled_date == orig_occupied_date

    # Apply the smart_busy move
    res = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule",
        headers=auth_headers,
        json={"target_date": orig_occupied_date, "mode": "smart_busy"},
    )
    assert res.status_code == 200
    r_data = res.json()
    assert r_data["applied"] is True
    assert r_data["busy_day_kept_free"] is True

    db_session.expire_all()
    assert db_session.get(PlannedWorkout, busy_run.id).scheduled_date == orig_occupied_date
    assert db_session.get(PlannedWorkout, occupied_run.id).scheduled_date != orig_busy_date
    assert db_session.get(PlannedWorkout, occupied_run.id).scheduled_date != orig_occupied_date


def test_swap_mode_trades_days_and_flags_adjacent_quality_warning(client, auth_headers, db_session):
    _profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=4,
        available_weekdays=[0, 2, 4, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
    )
    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category == "run"],
        key=lambda w: w.scheduled_date,
    )
    quality_runs = [w for w in wk1_runs if w.is_quality_session]
    easy_runs = [w for w in wk1_runs if not w.is_quality_session and w.workout_type != "long_easy"]
    assert len(quality_runs) >= 2
    assert len(easy_runs) >= 1
    q1, q2 = quality_runs[0], quality_runs[1]
    easy = easy_runs[0]

    # Place q1 adjacent to q2 by swapping q1 with a day 1 day from q2 (using easy if non-adjacent, else q2 - 1d)
    cand_minus = (date.fromisoformat(q2.scheduled_date) - timedelta(days=1)).isoformat()
    cand_plus = (date.fromisoformat(q2.scheduled_date) + timedelta(days=1)).isoformat()
    adj_date = cand_minus if cand_minus != q1.scheduled_date else cand_plus

    # Move easy onto adj_date first so swap mode exercises a true 2-way day swap
    if easy.scheduled_date != adj_date:
        client.post(
            f"/api/v1/workouts/{easy.id}/reschedule",
            headers=auth_headers,
            json={"target_date": adj_date, "mode": "stack"},
        )

    q1_orig = q1.scheduled_date
    res = client.post(
        f"/api/v1/workouts/{q1.id}/reschedule",
        headers=auth_headers,
        json={"target_date": adj_date, "mode": "swap"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["applied"] is True
    assert data["swapped_workout_id"] == easy.id
    assert data["busy_day_kept_free"] is False
    assert any("Back-to-back intensity warning" in w for w in data["warnings"])
    db_session.expire_all()
    assert db_session.get(PlannedWorkout, q1.id).scheduled_date == adj_date
    assert db_session.get(PlannedWorkout, easy.id).scheduled_date == q1_orig


def test_full_week_requires_resolution_then_drop_easy_and_stack_work(client, auth_headers, db_session):
    _profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=7,
        available_weekdays=[0, 1, 2, 3, 4, 5, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
    )
    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category == "run"],
        key=lambda w: w.scheduled_date,
    )
    assert len(wk1_runs) == 7
    busy_run = wk1_runs[0]
    target_run = wk1_runs[2]
    orig_busy_date = busy_run.scheduled_date

    # Ask returns requires_resolution without modifying DB
    ask_res = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule",
        headers=auth_headers,
        json={"target_date": target_run.scheduled_date, "mode": "smart_busy", "full_week_action": "ask"},
    )
    assert ask_res.status_code == 200
    ask_data = ask_res.json()
    assert ask_data["requires_resolution"] is True
    assert ask_data["applied"] is False
    assert "drop_easy" in ask_data["resolution_options"]
    assert "stack" in ask_data["resolution_options"]
    assert ask_data["candidate_drop_workout"] is not None

    # Preview Stack option cleanly flags stack warning
    stack_prev = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule/preview",
        headers=auth_headers,
        json={"target_date": target_run.scheduled_date, "mode": "smart_busy", "full_week_action": "stack"},
    )
    assert stack_prev.status_code == 200
    assert stack_prev.json()["requires_resolution"] is False
    assert any("stacked" in w.lower() for w in stack_prev.json()["warnings"])

    # Execute drop_easy keeps busy day completely free and skips sacrificed easy run
    drop_res = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule",
        headers=auth_headers,
        json={"target_date": target_run.scheduled_date, "mode": "smart_busy", "full_week_action": "drop_easy"},
    )
    assert drop_res.status_code == 200
    drop_data = drop_res.json()
    assert drop_data["applied"] is True
    assert drop_data["busy_day_kept_free"] is True
    dropped_mv = [m for m in drop_data["moves"] if m["action"] == "drop_easy"]
    assert len(dropped_mv) == 1

    db_session.expire_all()
    assert db_session.get(PlannedWorkout, busy_run.id).scheduled_date == target_run.scheduled_date
    assert db_session.get(PlannedWorkout, dropped_mv[0]["workout_id"]).status == "skipped"
    still_on_busy = [
        w
        for w in db_session.query(PlannedWorkout).filter(PlannedWorkout.week_id == weeks[0].id).all()
        if w.category in {"run", "race"} and w.status == "scheduled" and w.scheduled_date == orig_busy_date
    ]
    assert still_on_busy == []


def test_auto_shuffle_busy_sunday_crosses_to_next_week_and_recomputes_target_volume(
    client, auth_headers, db_session, monkeypatch
):
    # Start plan on the current Monday so Sunday is in the future (or today)
    monday = date.today() - timedelta(days=date.today().weekday())
    sunday = monday + timedelta(days=6)
    _profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=4,
        available_weekdays=[0, 2, 4, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
        start_monday=monday,
    )
    wk1 = weeks[0]
    wk2 = weeks[1]
    sunday_run = next(w for w in workouts if w.week_id == wk1.id and w.scheduled_date == sunday.isoformat())
    wk1_vol_before = wk1.target_volume_km
    wk2_vol_before = wk2.target_volume_km

    # Simulate today == Sunday so all Mon..Sat dates in wk1 are past and auto_shuffle crosses to wk2
    class _SundayDate(date):
        @classmethod
        def today(cls) -> date:
            return sunday

    monkeypatch.setattr("app.engines.plan_adjuster.date", _SundayDate)

    res = client.post(
        f"/api/v1/workouts/{sunday_run.id}/reschedule",
        headers=auth_headers,
        json={"mode": "auto_shuffle"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["applied"] is True
    assert data["crosses_week"] is True
    assert data["busy_day_kept_free"] is True
    assert data["target_date"] >= wk2.start_date
    assert data["target_date"] <= wk2.end_date

    db_session.expire_all()
    moved = db_session.get(PlannedWorkout, sunday_run.id)
    assert moved.week_id == wk2.id
    assert round(db_session.get(PlanWeek, wk1.id).target_volume_km, 1) < round(wk1_vol_before, 1)
    assert round(db_session.get(PlanWeek, wk2.id).target_volume_km, 1) > round(wk2_vol_before, 1)


def test_companion_strength_and_mobility_shift_toggle(client, auth_headers, db_session):
    _profile, plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=3,
        available_weekdays=[0, 2, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
    )
    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category == "run"],
        key=lambda w: w.scheduled_date,
    )
    busy_run = wk1_runs[0]
    busy_date = busy_run.scheduled_date
    target_date = (date.fromisoformat(busy_date) + timedelta(days=1)).isoformat()

    str_wo = PlannedWorkout(
        id="wo_comp_str",
        plan_id=plan.id,
        week_id=weeks[0].id,
        scheduled_date=busy_date,
        category="strength",
        workout_type="strength",
        title="Runner Strength",
        subtitle="25m",
        description="Strength",
        planned_distance_km=0.0,
        planned_duration_min=25,
        is_quality_session=False,
        status="scheduled",
    )
    mob_wo = PlannedWorkout(
        id="wo_comp_mob",
        plan_id=plan.id,
        week_id=weeks[0].id,
        scheduled_date=busy_date,
        category="mobility",
        workout_type="mobility",
        title="Runner Mobility",
        subtitle="15m",
        description="Mobility",
        planned_distance_km=0.0,
        planned_duration_min=15,
        is_quality_session=False,
        status="scheduled",
    )
    db_session.add_all([str_wo, mob_wo])
    db_session.commit()

    # With include_companion_sessions=False, strength/mobility stay on busy_date
    prev_off = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule/preview",
        headers=auth_headers,
        json={"target_date": target_date, "mode": "smart_busy", "include_companion_sessions": False},
    )
    assert prev_off.status_code == 200
    assert all(m["action"] != "companion_move" for m in prev_off.json()["moves"])

    # With include_companion_sessions=True, both companion sessions move off busy_date
    res_on = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule",
        headers=auth_headers,
        json={"target_date": target_date, "mode": "smart_busy", "include_companion_sessions": True},
    )
    assert res_on.status_code == 200
    data_on = res_on.json()
    comp_moves = [m for m in data_on["moves"] if m["action"] == "companion_move"]
    assert len(comp_moves) == 2

    db_session.expire_all()
    assert db_session.get(PlannedWorkout, busy_run.id).scheduled_date == target_date
    assert db_session.get(PlannedWorkout, str_wo.id).scheduled_date != busy_date
    assert db_session.get(PlannedWorkout, mob_wo.id).scheduled_date != busy_date


def test_reschedule_triggers_intervals_auto_sync_and_cleans_dropped_easy(
    client, auth_headers, db_session, monkeypatch
):
    profile, _plan, weeks, workouts = _seed_plan(
        db_session,
        days_per_week=7,
        available_weekdays=[0, 1, 2, 3, 4, 5, 6],
        long_run_weekday=6,
        include_strength=False,
        include_mobility=False,
    )
    profile.intervals_api_key = "test-intervals-key"
    profile.intervals_athlete_id = "i12345"
    profile.intervals_auto_sync = True
    db_session.commit()

    push_calls: list[list[str]] = []

    async def fake_push(db, prof):
        skipped_with_ev = [
            w.id
            for w in db.query(PlannedWorkout)
            .filter(PlannedWorkout.status == "skipped", PlannedWorkout.intervals_event_id.is_not(None))
            .all()
        ]
        push_calls.append(skipped_with_ev)
        return {"pushed": 6, "skipped_deleted": len(skipped_with_ev), "stale_deleted": 0}

    monkeypatch.setattr("app.routers.plans.push_planned_workouts_to_intervals", fake_push)

    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category == "run"],
        key=lambda w: w.scheduled_date,
    )
    busy_run = wk1_runs[0]
    target_run = wk1_runs[1]
    easy_target = next(w for w in wk1_runs[1:] if not w.is_quality_session)
    easy_target.intervals_event_id = "998877"
    db_session.commit()

    res = client.post(
        f"/api/v1/workouts/{busy_run.id}/reschedule",
        headers=auth_headers,
        json={
            "target_date": easy_target.scheduled_date if not target_run.is_quality_session else target_run.scheduled_date,
            "mode": "smart_busy",
            "full_week_action": "drop_easy",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["applied"] is True
    assert data["intervals_synced"] is True
    dropped_ids = [m["workout_id"] for m in data["moves"] if m["action"] == "drop_easy"]
    assert len(dropped_ids) == 1
    db_session.expire_all()
    assert db_session.get(PlannedWorkout, dropped_ids[0]).status == "skipped"
    assert len(push_calls) == 1

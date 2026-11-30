"""Tests for all 9 Runna-style plan types, live adjustments, life events, and missed runs."""

from __future__ import annotations

from datetime import date, timedelta
import json

from app.engines.plan_adjuster import apply_life_event, handle_workout_status, reconfigure_plan, reschedule_workout
from app.engines.plan_generator import PLAN_TYPE_SPECS, compute_goal_summary, generate_plan_bundle
from app.models import AthleteProfile, PlanLifeEvent, PlannedWorkout, new_id


def test_all_nine_plan_types_generate_valid_periodisation(db_session):
    profile = db_session.get(AthleteProfile, "default")
    for plan_type in PLAN_TYPE_SPECS:
        plan, weeks, workouts = generate_plan_bundle(
            profile,
            plan_type=plan_type,
            start_date_str="2026-12-07",  # Monday
            days_per_week=4,
            available_weekdays=[0, 1, 3, 5, 6],
            long_run_weekday=6,
            include_strength=True,
            include_mobility=True,
        )
        assert plan.plan_type == plan_type
        assert len(weeks) >= 4
        assert len(workouts) >= len(weeks) * 3
        if plan_type.startswith("race_"):
            phases = [w.phase for w in weeks]
            assert phases[-1] == "race"
            assert any(w.workout_type == "race_a" for w in workouts)
        # Verify steps_json is valid JSON on every running workout
        for wo in workouts:
            steps = json.loads(wo.steps_json)
            assert isinstance(steps, list)
            if wo.category == "run":
                assert len(steps) >= 1


def test_reschedule_swap_warns_on_adjacent_hard_days(db_session):
    profile = db_session.get(AthleteProfile, "default")
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_10k",
        start_date_str=monday.isoformat(),
        days_per_week=4,
        available_weekdays=[0, 1, 3, 5, 6],
        long_run_weekday=6,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    wk1_runs = sorted(
        [w for w in workouts if w.week_id == weeks[0].id and w.category == "run"],
        key=lambda w: w.scheduled_date,
    )
    quality_runs = [w for w in wk1_runs if w.is_quality_session]
    assert len(quality_runs) >= 2
    q1, q2 = quality_runs[0], quality_runs[1]
    adj_date = (date.fromisoformat(q2.scheduled_date) - timedelta(days=1)).isoformat()
    res = reschedule_workout(db_session, q1, adj_date, allow_swap=True)
    assert any("Back-to-back intensity warning" in w for w in res["warnings"])


def test_mid_plan_reconfigure_preserves_completed_past_weeks(db_session):
    profile = db_session.get(AthleteProfile, "default")
    past_monday = date.today() - timedelta(days=date.today().weekday() + 14)
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_half",
        start_date_str=past_monday.isoformat(),
        weeks=10,
        days_per_week=4,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    past_wk = weeks[0]
    past_ids_before = {
        w.id for w in db_session.query(PlannedWorkout).filter(PlannedWorkout.week_id == past_wk.id).all()
    }

    reconfigure_plan(
        db_session,
        plan,
        {"days_per_week": 5, "terrain": "hilly", "current_vdot": 48.0, "include_strength": False},
        profile,
    )
    db_session.commit()

    past_ids_after = {
        w.id for w in db_session.query(PlannedWorkout).filter(PlannedWorkout.week_id == past_wk.id).all()
    }
    assert past_ids_before == past_ids_after
    assert plan.days_per_week == 5
    assert plan.current_vdot == 48.0


def test_life_events_and_missed_run_rebalance(db_session):
    profile = db_session.get(AthleteProfile, "default")
    monday = date.today() - timedelta(days=date.today().weekday())
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_10k",
        start_date_str=monday.isoformat(),
        weeks=8,
        days_per_week=4,
        available_weekdays=[0, 2, 4, 6],
        long_run_weekday=6,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    # Insert Holiday pause on Week 2 Monday..Wednesday
    wk2_start = date.fromisoformat(weeks[1].start_date)
    evt = PlanLifeEvent(
        id=new_id("evt"),
        plan_id=plan.id,
        event_type="holiday_pause",
        title="Ski Trip",
        start_date=wk2_start.isoformat(),
        end_date=(wk2_start + timedelta(days=2)).isoformat(),
    )
    db_session.add(evt)
    db_session.flush()
    touched = apply_life_event(db_session, plan, evt, profile)
    assert any(w.status == "skipped" for w in touched)

    # Insert B-Race on Week 4 Saturday
    b_date = (date.fromisoformat(weeks[3].start_date) + timedelta(days=5)).isoformat()
    b_evt = PlanLifeEvent(
        id=new_id("evt"),
        plan_id=plan.id,
        event_type="b_race",
        title="Parkrun 5K Tune-Up",
        start_date=b_date,
        end_date=b_date,
        distance_m=5000,
    )
    db_session.add(b_evt)
    db_session.flush()
    b_touched = apply_life_event(db_session, plan, b_evt, profile)
    assert any(w.workout_type == "race_b" for w in b_touched)

    # Missed quality run rebalance in Week 5
    wk5_q = next(
        (w for w in workouts if w.week_id == weeks[4].id and w.is_quality_session and w.status == "scheduled"),
        None,
    )
    if wk5_q:
        res = handle_workout_status(db_session, wk5_q, "rebalance_week")
        assert res["action"] == "rebalance_week"


def test_goal_race_time_gradual_bridging_and_reconfigure(db_session):
    profile = db_session.get(AthleteProfile, "default")
    monday = date.today() - timedelta(days=date.today().weekday())
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_5k",
        start_date_str=monday.isoformat(),
        vdot_override=35.0,       # ~27:10 5K current fitness
        target_time_s=1500,       # 25:00 5K goal (5:00/km)
        weeks=8,
        days_per_week=4,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    summary = compute_goal_summary(plan)
    assert summary["target_time_s"] == 1500
    assert summary["goal_pace_sec_km"] == 300
    assert summary["gap_seconds"] > 60
    assert summary["feasibility"] in {"achievable", "stretch"}

    # Week 1 easy pace starts safely near VDOT 35, while Peak week sharpens toward goal
    wk1_easy = next(w for w in workouts if w.week_id == weeks[0].id and w.workout_type in {"easy", "easy_strides"})
    wk_peak_easy = next(w for w in workouts if w.week_id == weeks[-2].id and w.workout_type in {"easy", "easy_strides"})
    assert wk_peak_easy.target_pace_sec_km < wk1_easy.target_pace_sec_km

    race_wo = next(w for w in workouts if w.workout_type == "race_a")
    assert race_wo.target_pace_sec_km == 300

    # Reconfigure target_time_s to 24:00 (1440s)
    reconfigure_plan(db_session, plan, {"target_time_s": 1440}, profile)
    db_session.commit()
    updated_summary = compute_goal_summary(plan)
    assert updated_summary["target_time_s"] == 1440
    assert updated_summary["goal_pace_sec_km"] == 288

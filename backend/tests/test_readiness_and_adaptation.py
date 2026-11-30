"""Tests for multi-sport TRIMP/ACWR, readiness, Pace Insights, and fatigue guardrails."""

from __future__ import annotations

from datetime import date, timedelta

from app.engines.adaptation import accept_proposal, evaluate_adaptations, match_activity_to_workout
from app.engines.plan_generator import generate_plan_bundle
from app.engines.readiness import compute_activity_load, recalculate_readiness_series
from app.models import Activity, AdaptationProposal, AthleteProfile, DailyReadiness, PlannedWorkout, new_id


def test_cross_sport_padel_load_and_fatigue_guardrail(db_session):
    profile = db_session.get(AthleteProfile, "default")
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_10k",
        start_date_str=monday.isoformat(),
        weeks=8,
        days_per_week=4,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)

    # Ensure a quality session sits within the next 48h
    hard_wo = next((w for w in workouts if w.is_quality_session and w.scheduled_date >= today.isoformat()), None)
    if hard_wo:
        hard_wo.scheduled_date = (today + timedelta(days=1)).isoformat()
    db_session.flush()

    # Log intense Padel match + low HRV + poor sleep yesterday/today
    yday = (today - timedelta(days=1)).isoformat()
    padel_load = compute_activity_load("padel", 90 * 60, avg_hr=158, max_hr=190, resting_hr=56, rpe=8)
    assert padel_load > 40.0

    db_session.add(
        Activity(
            id=new_id("act"),
            external_uid="padel-intense-1",
            source="health_auto_export",
            sport_type="padel",
            is_running=False,
            name="Padel Match",
            start_time=f"{yday}T19:00:00Z",
            local_date=yday,
            duration_s=90 * 60,
            distance_m=0.0,
            avg_hr=158,
            training_load=padel_load,
            rpe=8,
            soreness_score=4,
        )
    )
    for d_off, hrv in [(5, 72.0), (4, 70.0), (3, 74.0), (2, 71.0), (1, 52.0), (0, 44.0)]:
        d_iso = (today - timedelta(days=d_off)).isoformat()
        db_session.add(
            DailyReadiness(
                date=d_iso,
                hrv_ms=hrv,
                resting_hr=64.0 if d_off == 0 else 55.0,
                sleep_hours=5.2 if d_off == 0 else 7.8,
            )
        )
    db_session.commit()

    latest_r = recalculate_readiness_series(db_session, profile)
    assert latest_r.readiness_score < 55.0
    assert latest_r.acwr > 1.2

    props = evaluate_adaptations(db_session, profile)
    fatigue_prop = next((p for p in props if p.proposal_type == "fatigue_adjust"), None)
    assert fatigue_prop is not None

    if hard_wo:
        res = accept_proposal(db_session, fatigue_prop, profile)
        assert res["accepted"] is True
        db_session.refresh(hard_wo)
        assert hard_wo.is_quality_session is False
        assert hard_wo.workout_type == "easy"


def test_pace_upgrade_proposal_re_paces_future_workouts(db_session):
    profile = db_session.get(AthleteProfile, "default")
    profile.current_vdot = 40.0
    monday = date.today() - timedelta(days=date.today().weekday() + 7)
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        plan_type="race_10k",
        start_date_str=monday.isoformat(),
        vdot_override=40.0,
        weeks=8,
        days_per_week=4,
    )
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.flush()

    quality_wos = [w for w in workouts if w.is_quality_session][:2]
    assert len(quality_wos) == 2

    # Complete two quality sessions ~6% faster than target with controlled RPE=7
    for idx, wo in enumerate(quality_wos):
        faster_pace = (wo.target_pace_sec_km or 300) * 0.93
        dur_s = int(round(wo.planned_distance_km * faster_pace))
        act = Activity(
            id=new_id("act"),
            external_uid=f"fast-q-{idx}",
            source="manual",
            sport_type="running",
            is_running=True,
            name=wo.title,
            start_time=f"{wo.scheduled_date}T08:00:00Z",
            local_date=wo.scheduled_date,
            duration_s=dur_s,
            distance_m=wo.planned_distance_km * 1000.0,
            avg_pace_sec_km=faster_pace,
            rpe=7,
            training_load=70.0,
        )
        db_session.add(act)
        db_session.flush()
        match_activity_to_workout(db_session, act, profile)

    props = evaluate_adaptations(db_session, profile)
    up = next((p for p in props if p.proposal_type == "pace_upgrade"), None)
    assert up is not None
    assert up.new_vdot > up.old_vdot

    future_wo = (
        db_session.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.scheduled_date >= date.today().isoformat(),
            PlannedWorkout.status == "scheduled",
            PlannedWorkout.category == "run",
        )
        .first()
    )
    old_pace = future_wo.target_pace_sec_km if future_wo else None

    res = accept_proposal(db_session, up, profile)
    db_session.commit()
    assert res["accepted"] is True
    assert plan.current_vdot == up.new_vdot

    if future_wo and old_pace:
        db_session.refresh(future_wo)
        assert future_wo.target_pace_sec_km < old_pace

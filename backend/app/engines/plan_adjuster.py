"""Live plan adjustments: workout rescheduling, mid-plan reconfigure, life events & missed-run handling."""

from __future__ import annotations

from datetime import date, timedelta
import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import AthleteProfile, PlanLifeEvent, PlanWeek, PlannedWorkout, TrainingPlan, new_id, utc_now_iso
from .plan_generator import PLAN_TYPE_SPECS, build_workouts_for_week, week_effective_vdot
from .vdot import format_pace, predict_race_time, training_paces, vdot_from_performance


def check_hard_day_adjacency(db: Session, plan_id: str, target_date: str, exclude_ids: set[str]) -> list[str]:
    """Warn if scheduling a quality run adjacent (<=1 day) to another quality run."""
    td = date.fromisoformat(target_date)
    adj_dates = {(td - timedelta(days=1)).isoformat(), td.isoformat(), (td + timedelta(days=1)).isoformat()}
    neighbors = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan_id,
            PlannedWorkout.scheduled_date.in_(adj_dates),
            PlannedWorkout.is_quality_session == True,  # noqa: E712
            PlannedWorkout.status.in_(["scheduled", "completed"]),
        )
        .all()
    )
    warnings = []
    for n in neighbors:
        if n.id not in exclude_ids:
            warnings.append(f"Back-to-back intensity warning: '{n.title}' is on {n.scheduled_date}.")
    return warnings


def reschedule_workout(
    db: Session,
    workout: PlannedWorkout,
    target_date: str,
    allow_swap: bool = True,
) -> dict[str, Any]:
    """Move a workout to `target_date`, swapping with an existing same-category workout if requested."""
    old_date = workout.scheduled_date
    existing = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == workout.plan_id,
            PlannedWorkout.scheduled_date == target_date,
            PlannedWorkout.category == workout.category,
            PlannedWorkout.id != workout.id,
            PlannedWorkout.status == "scheduled",
        )
        .first()
    )

    swapped_id = None
    now_iso = utc_now_iso()
    if existing and allow_swap:
        existing.scheduled_date = old_date
        existing.updated_at = now_iso
        swapped_id = existing.id

    workout.scheduled_date = target_date
    workout.updated_at = now_iso

    # Keep week_id synchronized with target_date's PlanWeek if present
    dest_week = (
        db.query(PlanWeek)
        .filter(
            PlanWeek.plan_id == workout.plan_id,
            PlanWeek.start_date <= target_date,
            PlanWeek.end_date >= target_date,
        )
        .first()
    )
    if dest_week:
        workout.week_id = dest_week.id

    if existing and swapped_id:
        src_week = (
            db.query(PlanWeek)
            .filter(
                PlanWeek.plan_id == workout.plan_id,
                PlanWeek.start_date <= old_date,
                PlanWeek.end_date >= old_date,
            )
            .first()
        )
        if src_week:
            existing.week_id = src_week.id

    db.flush()
    warnings: list[str] = []
    if workout.is_quality_session:
        warnings.extend(check_hard_day_adjacency(db, workout.plan_id, target_date, {workout.id}))
    if existing and existing.is_quality_session:
        warnings.extend(check_hard_day_adjacency(db, workout.plan_id, old_date, {existing.id}))

    return {"moved_workout_id": workout.id, "swapped_workout_id": swapped_id, "warnings": warnings}


def reconfigure_plan(
    db: Session,
    plan: TrainingPlan,
    updates: dict[str, Any],
    profile: AthleteProfile,
) -> TrainingPlan:
    """Update mid-plan preferences while preserving completed history untouched."""
    now_iso = utc_now_iso()
    if updates.get("name"):
        plan.name = updates["name"]
    if updates.get("days_per_week") is not None:
        plan.days_per_week = int(updates["days_per_week"])
    if updates.get("available_weekdays") is not None:
        plan.available_weekdays_json = json.dumps(sorted({int(d) % 7 for d in updates["available_weekdays"]}))
    if updates.get("long_run_weekday") is not None:
        plan.long_run_weekday = int(updates["long_run_weekday"]) % 7
    if updates.get("difficulty") is not None:
        plan.difficulty = updates["difficulty"]
    if updates.get("volume_progression") is not None:
        plan.volume_progression = updates["volume_progression"]
    if updates.get("terrain") is not None:
        plan.terrain = updates["terrain"]
    if updates.get("include_strength") is not None:
        plan.include_strength = bool(updates["include_strength"])
    if updates.get("include_mobility") is not None:
        plan.include_mobility = bool(updates["include_mobility"])
    if updates.get("current_vdot") is not None:
        plan.current_vdot = round(float(updates["current_vdot"]), 2)
        plan.predicted_race_time_s = predict_race_time(plan.current_vdot, plan.target_distance_m)
        profile.current_vdot = plan.current_vdot
        profile.updated_at = now_iso
    if updates.get("target_time_s") is not None:
        plan.target_time_s = int(updates["target_time_s"])
    if updates.get("race_date") is not None:
        plan.race_date = updates["race_date"]

    today_iso = date.today().isoformat()
    all_weeks = db.query(PlanWeek).filter(PlanWeek.plan_id == plan.id).order_by(PlanWeek.week_number).all()
    num_weeks = len(all_weeks)
    goal_vdot = (
        vdot_from_performance(plan.target_distance_m, plan.target_time_s)
        if plan.target_time_s
        else plan.current_vdot
    )

    for wk in all_weeks:
        # Preserve past weeks completely; update current/future weeks' uncompleted sessions
        if wk.end_date < today_iso:
            continue
        future_scheduled = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.week_id == wk.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
            )
            .all()
        )
        for wo in future_scheduled:
            db.delete(wo)
        db.flush()

        eff_vdot = week_effective_vdot(plan.current_vdot, goal_vdot, wk.week_number, num_weeks)
        wk_paces = training_paces(eff_vdot)
        rebuilt = build_workouts_for_week(
            plan,
            wk,
            num_weeks,
            wk_paces,
            profile.unit_system,
            getattr(profile, "strength_equipment", "dumbbells"),
        )
        for wo in rebuilt:
            if wo.scheduled_date >= today_iso:
                db.add(wo)

    plan.updated_at = now_iso
    db.flush()
    return plan


def apply_life_event(
    db: Session,
    plan: TrainingPlan,
    event: PlanLifeEvent,
    profile: AthleteProfile,
) -> list[PlannedWorkout]:
    """Adjust scheduled workouts around Holiday, Illness/Injury, or B-Race events."""
    start_iso = event.start_date
    end_iso = event.end_date or event.start_date
    now_iso = utc_now_iso()
    touched: list[PlannedWorkout] = []

    affected = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.scheduled_date >= start_iso,
            PlannedWorkout.scheduled_date <= end_iso,
            PlannedWorkout.status == "scheduled",
        )
        .all()
    )

    if event.event_type in {"holiday_pause", "illness_injury"}:
        for wo in affected:
            wo.status = "skipped"
            wo.subtitle = f"Paused ({event.title})"
            wo.updated_at = now_iso
            touched.append(wo)

        # Ease the first 7 days back after pause/illness
        return_start = (date.fromisoformat(end_iso) + timedelta(days=1)).isoformat()
        return_end = (date.fromisoformat(end_iso) + timedelta(days=7)).isoformat()
        scale = 0.70 if event.event_type == "illness_injury" else 0.85
        paces = training_paces(plan.current_vdot)
        easy_p = paces["easy"]
        post_workouts = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= return_start,
                PlannedWorkout.scheduled_date <= return_end,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for wo in post_workouts:
            wo.planned_distance_km = round(max(2.5, wo.planned_distance_km * scale), 1)
            if wo.is_quality_session and event.event_type == "illness_injury":
                wo.is_quality_session = False
                wo.workout_type = "easy"
                wo.title = "Return-to-Run Easy"
                wo.target_pace_sec_km = easy_p["target"]
                wo.target_pace_fast_sec_km = easy_p["fast"]
                wo.target_pace_slow_sec_km = easy_p["slow"]
                wo.steps_json = json.dumps(
                    [{"kind": "easy", "label": "Easy Return", "duration_type": "distance_m", "duration_value": int(wo.planned_distance_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": easy_p["fast"], "target_pace_slow_sec_km": easy_p["slow"], "target_hr_zone": 2}]
                )
            wo.subtitle = f"{wo.planned_distance_km:.1f}km · Return ramp ({int(scale * 100)}%)"
            wo.updated_at = now_iso
            touched.append(wo)

    elif event.event_type == "holiday_reduced":
        paces = training_paces(plan.current_vdot)
        easy_p = paces["easy"]
        for wo in affected:
            if wo.category == "run":
                wo.is_quality_session = False
                wo.workout_type = "easy"
                wo.planned_distance_km = round(max(3.0, wo.planned_distance_km * 0.65), 1)
                wo.title = "Holiday Maintenance Easy"
                wo.subtitle = f"{wo.planned_distance_km:.1f}km @ {format_pace(easy_p['target'], profile.unit_system)}"
                wo.target_pace_sec_km = easy_p["target"]
                wo.target_pace_fast_sec_km = easy_p["fast"]
                wo.target_pace_slow_sec_km = easy_p["slow"]
                wo.steps_json = json.dumps(
                    [{"kind": "easy", "label": "Holiday Easy", "duration_type": "distance_m", "duration_value": int(wo.planned_distance_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": easy_p["fast"], "target_pace_slow_sec_km": easy_p["slow"], "target_hr_zone": 2}]
                )
                wo.updated_at = now_iso
                touched.append(wo)

    elif event.event_type == "b_race":
        dist_km = round((event.distance_m or 10000) / 1000.0, 2)
        paces = training_paces(plan.current_vdot)
        tgt_p = paces["threshold"] if dist_km <= 12.0 else paces["half_marathon"]
        easy_p = paces["easy"]
        race_day_wo = next((w for w in affected if w.category in {"run", "race"}), None)
        if race_day_wo is None:
            wk = (
                db.query(PlanWeek)
                .filter(PlanWeek.plan_id == plan.id, PlanWeek.start_date <= start_iso, PlanWeek.end_date >= start_iso)
                .first()
            )
            if wk:
                race_day_wo = PlannedWorkout(
                    id=new_id("wo"),
                    plan_id=plan.id,
                    week_id=wk.id,
                    scheduled_date=start_iso,
                    category="race",
                    workout_type="race_b",
                    title=f"B-Race: {event.title}",
                    status="scheduled",
                )
                db.add(race_day_wo)
        if race_day_wo:
            race_day_wo.category = "race"
            race_day_wo.workout_type = "race_b"
            race_day_wo.title = f"B-Race: {event.title}"
            race_day_wo.planned_distance_km = dist_km
            race_day_wo.planned_duration_min = max(20, int(round(dist_km * tgt_p["target"] / 60.0)))
            race_day_wo.target_pace_sec_km = tgt_p["target"]
            race_day_wo.target_pace_fast_sec_km = tgt_p["fast"]
            race_day_wo.target_pace_slow_sec_km = tgt_p["slow"]
            race_day_wo.is_quality_session = True
            race_day_wo.subtitle = f"{dist_km:.1f}km tune-up @ {format_pace(tgt_p['target'], profile.unit_system)}"
            race_day_wo.steps_json = json.dumps(
                [{"kind": "work", "label": event.title, "duration_type": "distance_m", "duration_value": int(dist_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": tgt_p["fast"], "target_pace_slow_sec_km": tgt_p["slow"], "target_hr_zone": 4}]
            )
            race_day_wo.updated_at = now_iso
            touched.append(race_day_wo)

        # Mini-taper 2 days before + recovery 1 day after
        b_d = date.fromisoformat(start_iso)
        pre_dates = {(b_d - timedelta(days=2)).isoformat(), (b_d - timedelta(days=1)).isoformat()}
        post_date = (b_d + timedelta(days=1)).isoformat()
        around = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date.in_(pre_dates | {post_date}),
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for wo in around:
            wo.is_quality_session = False
            wo.workout_type = "recovery" if wo.scheduled_date == post_date else "easy"
            wo.planned_distance_km = round(min(wo.planned_distance_km, 5.0), 1)
            wo.title = "Post-B-Race Recovery" if wo.scheduled_date == post_date else "B-Race Mini-Taper Shakeout"
            wo.target_pace_sec_km = easy_p["target"]
            wo.target_pace_fast_sec_km = easy_p["fast"]
            wo.target_pace_slow_sec_km = easy_p["slow"]
            wo.subtitle = f"{wo.planned_distance_km:.1f}km easy shakeout"
            wo.updated_at = now_iso
            touched.append(wo)

    db.flush()
    return touched


def handle_workout_status(
    db: Session,
    workout: PlannedWorkout,
    action: str,
) -> dict[str, Any]:
    """Handle complete/skip/missed/shift_tomorrow/rebalance_week actions."""
    now_iso = utc_now_iso()
    if action in {"complete", "skip", "missed", "scheduled"}:
        status_map = {"complete": "completed", "skip": "skipped", "missed": "missed", "scheduled": "scheduled"}
        workout.status = status_map[action]
        workout.updated_at = now_iso
        db.flush()
        return {"workout_id": workout.id, "status": workout.status, "action": action}

    if action == "shift_tomorrow":
        tomorrow = (date.fromisoformat(workout.scheduled_date) + timedelta(days=1)).isoformat()
        res = reschedule_workout(db, workout, tomorrow, allow_swap=False)
        return {"workout_id": workout.id, "status": workout.status, "action": action, **res}

    if action == "rebalance_week":
        workout.status = "missed"
        workout.updated_at = now_iso
        # Drop lowest-priority easy run later in same week if any, to protect key sessions without stacking
        today_iso = date.today().isoformat()
        week_easy = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.week_id == workout.week_id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.is_quality_session == False,  # noqa: E712
                PlannedWorkout.category == "run",
                PlannedWorkout.id != workout.id,
            )
            .order_by(PlannedWorkout.planned_distance_km.asc())
            .first()
        )
        dropped_id = None
        if week_easy and workout.is_quality_session:
            # Replace sacrificed easy run with the missed quality workout
            target_d = week_easy.scheduled_date
            week_easy.status = "skipped"
            week_easy.subtitle = "Replaced to rebalance week"
            week_easy.updated_at = now_iso
            dropped_id = week_easy.id
            workout.scheduled_date = target_d
            workout.status = "scheduled"
        db.flush()
        return {"workout_id": workout.id, "dropped_easy_id": dropped_id, "action": action}

    return {"workout_id": workout.id, "status": workout.status}

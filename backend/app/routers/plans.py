"""Training plan generation, adjustment, Watch .FIT export, and life event endpoints."""

from __future__ import annotations

from datetime import date
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import get_db
from ..engines.adaptation import evaluate_adaptations
from ..engines.baseline import assess_baseline
from ..engines.intervals_icu import push_planned_workouts_to_intervals
from ..engines.plan_adjuster import (
    apply_life_event,
    apply_reschedule_plan,
    build_reschedule_options,
    handle_workout_status,
    plan_reschedule,
    reconfigure_plan,
    reschedule_workout,
)
from ..engines.plan_generator import PLAN_TYPE_SPECS, compute_goal_summary, generate_plan_bundle
from ..engines.readiness import compute_activity_load, recalculate_readiness_series
from ..engines.strength_library import (
    EQUIPMENT_MODES,
    build_strength_or_mobility_spec,
    get_exercise_history_map,
    list_library_templates,
)
from ..engines.vdot import training_paces
from ..engines.workout_export import workout_to_fit_bytes, workout_to_watch_card
from ..models import Activity, PlanLifeEvent, PlanWeek, PlannedWorkout, StrengthLog, TrainingPlan, new_id, utc_now_iso
from ..schemas import (
    LifeEventCreateRequest,
    PlanCreateRequest,
    PlanReconfigureRequest,
    StrengthSessionCompleteRequest,
    WorkoutRescheduleRequest,
    WorkoutStatusRequest,
    WorkoutTreadmillRequest,
)
from . import get_profile, serialize_plan, serialize_workout

router = APIRouter(prefix="/api/v1", tags=["plans"], dependencies=[Depends(require_auth)])


@router.get("/baseline")
def get_baseline(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    return assess_baseline(db, profile)


@router.post("/plans/preview")
def preview_plan(payload: PlanCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    plan, weeks, workouts = generate_plan_bundle(
        profile,
        name=payload.name,
        plan_type=payload.plan_type,
        start_date_str=payload.start_date,
        race_date_str=payload.race_date,
        weeks=payload.weeks,
        benchmark_distance_m=payload.benchmark_distance_m,
        benchmark_time_s=payload.benchmark_time_s,
        vdot_override=payload.vdot,
        target_time_s=payload.target_time_s,
        days_per_week=payload.days_per_week,
        available_weekdays=payload.available_weekdays,
        long_run_weekday=payload.long_run_weekday,
        difficulty=payload.difficulty,
        volume_progression=payload.volume_progression,
        starting_weekly_km=payload.starting_weekly_km,
        terrain=payload.terrain,
        include_strength=payload.include_strength,
        include_mobility=payload.include_mobility,
    )
    return {
        "name": plan.name,
        "plan_type": plan.plan_type,
        "total_weeks": len(weeks),
        "start_date": plan.start_date,
        "end_date": plan.end_date,
        "race_date": plan.race_date,
        "baseline_vdot": plan.baseline_vdot,
        "target_time_s": plan.target_time_s,
        "predicted_race_time_s": plan.predicted_race_time_s,
        "goal_summary": compute_goal_summary(plan),
        "starting_weekly_km": plan.starting_weekly_km,
        "peak_weekly_km": plan.peak_weekly_km,
        "training_paces": training_paces(plan.current_vdot),
        "weeks_summary": [
            {"week_number": w.week_number, "phase": w.phase, "target_volume_km": w.target_volume_km, "is_deload": w.is_deload}
            for w in weeks
        ],
        "workout_count": len(workouts),
    }


@router.post("/plans", status_code=status.HTTP_201_CREATED)
async def create_plan(payload: PlanCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    # Archive any existing active plans
    for old in db.query(TrainingPlan).filter(TrainingPlan.status == "active").all():
        old.status = "archived"
        old.updated_at = utc_now_iso()

    plan, weeks, workouts = generate_plan_bundle(
        profile,
        name=payload.name,
        plan_type=payload.plan_type,
        start_date_str=payload.start_date,
        race_date_str=payload.race_date,
        weeks=payload.weeks,
        benchmark_distance_m=payload.benchmark_distance_m,
        benchmark_time_s=payload.benchmark_time_s,
        vdot_override=payload.vdot,
        target_time_s=payload.target_time_s,
        days_per_week=payload.days_per_week,
        available_weekdays=payload.available_weekdays,
        long_run_weekday=payload.long_run_weekday,
        difficulty=payload.difficulty,
        volume_progression=payload.volume_progression,
        starting_weekly_km=payload.starting_weekly_km,
        terrain=payload.terrain,
        include_strength=payload.include_strength,
        include_mobility=payload.include_mobility,
    )

    profile.current_vdot = plan.current_vdot
    profile.vdot_source = "benchmark" if payload.benchmark_time_s else "plan_init"
    profile.updated_at = utc_now_iso()

    db.add(plan)
    db.flush()
    for w in weeks:
        db.add(w)
    db.flush()
    for wo in workouts:
        db.add(wo)
    db.commit()

    if profile.intervals_auto_sync and profile.intervals_api_key:
        try:
            await push_planned_workouts_to_intervals(db, profile)
        except Exception:
            pass

    return serialize_plan(db, plan)


@router.get("/plans/types")
def list_plan_types() -> list[dict[str, Any]]:
    return [{"plan_type": k, **v} for k, v in PLAN_TYPE_SPECS.items()]


@router.get("/plans/active")
def get_active_plan(db: Session = Depends(get_db)) -> dict[str, Any]:
    plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
    if not plan:
        raise HTTPException(status_code=404, detail="No active training plan")
    return serialize_plan(db, plan)


@router.patch("/plans/{plan_id}")
async def update_plan(plan_id: str, payload: PlanReconfigureRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    plan = db.get(TrainingPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    profile = get_profile(db)
    reconfigure_plan(db, plan, payload.model_dump(exclude_none=True), profile)
    db.commit()

    if profile.intervals_auto_sync and profile.intervals_api_key:
        try:
            await push_planned_workouts_to_intervals(db, profile)
        except Exception:
            pass

    return serialize_plan(db, plan)


def _validate_reschedule_payload(payload: WorkoutRescheduleRequest) -> str:
    mode = payload.mode or ("swap" if payload.allow_swap else "stack")
    if mode != "auto_shuffle":
        if not payload.target_date:
            raise HTTPException(status_code=400, detail="target_date is required unless mode='auto_shuffle'")
        try:
            date.fromisoformat(payload.target_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid ISO target_date") from exc
    return mode


@router.get("/workouts/{workout_id}/reschedule-options")
def get_workout_reschedule_options(
    workout_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    profile = get_profile(db)
    return build_reschedule_options(db, wo, profile)


@router.post("/workouts/{workout_id}/reschedule/preview")
def preview_reschedule_workout_endpoint(
    workout_id: str,
    payload: WorkoutRescheduleRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    mode = _validate_reschedule_payload(payload)
    return plan_reschedule(
        db,
        wo,
        target_date=payload.target_date,
        mode=mode,
        full_week_action=payload.full_week_action,
        include_companion_sessions=payload.include_companion_sessions,
    )


@router.post("/workouts/{workout_id}/reschedule")
async def reschedule_workout_endpoint(
    workout_id: str,
    payload: WorkoutRescheduleRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    mode = _validate_reschedule_payload(payload)

    res = apply_reschedule_plan(
        db,
        wo,
        target_date=payload.target_date,
        mode=mode,
        full_week_action=payload.full_week_action,
        include_companion_sessions=payload.include_companion_sessions,
    )
    intervals_synced = False
    if res.get("applied"):
        db.commit()
        profile = get_profile(db)
        if profile.intervals_auto_sync and profile.intervals_api_key:
            try:
                await push_planned_workouts_to_intervals(db, profile)
                intervals_synced = True
            except Exception:
                intervals_synced = False
    res["intervals_synced"] = intervals_synced
    return res


@router.post("/workouts/{workout_id}/status")
async def workout_status_endpoint(
    workout_id: str,
    payload: WorkoutStatusRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    res = handle_workout_status(db, wo, payload.action)
    db.commit()
    profile = get_profile(db)
    if profile.intervals_auto_sync and profile.intervals_api_key:
        try:
            await push_planned_workouts_to_intervals(db, profile)
        except Exception:
            pass
    return res


@router.patch("/workouts/{workout_id}/treadmill")
def toggle_treadmill(
    workout_id: str,
    payload: WorkoutTreadmillRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    wo.treadmill_mode = payload.treadmill_mode
    wo.updated_at = utc_now_iso()
    db.commit()
    return serialize_workout(wo)


@router.get("/workouts/{workout_id}/export.fit")
def export_workout_fit(workout_id: str, db: Session = Depends(get_db)) -> Response:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    profile = get_profile(db)
    raw = workout_to_fit_bytes(wo, profile)
    slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in wo.title)[:40]
    return Response(
        content=raw,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{slug}-{wo.scheduled_date}.fit"'},
    )


@router.get("/workouts/{workout_id}/watch-card")
def get_watch_card(workout_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    profile = get_profile(db)
    return workout_to_watch_card(wo, profile)


@router.post("/plans/{plan_id}/life-events", status_code=status.HTTP_201_CREATED)
async def add_life_event(
    plan_id: str,
    payload: LifeEventCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    plan = db.get(TrainingPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    profile = get_profile(db)
    evt = PlanLifeEvent(
        id=new_id("evt"),
        plan_id=plan.id,
        event_type=payload.event_type,
        title=payload.title,
        start_date=payload.start_date,
        end_date=payload.end_date or payload.start_date,
        distance_m=payload.distance_m,
        priority=payload.priority,
        notes=payload.notes,
        applied=True,
        created_at=utc_now_iso(),
    )
    db.add(evt)
    db.flush()
    touched = apply_life_event(db, plan, evt, profile)
    db.commit()

    if profile.intervals_auto_sync and profile.intervals_api_key:
        try:
            await push_planned_workouts_to_intervals(db, profile)
        except Exception:
            pass

    return {"event_id": evt.id, "touched_workouts": len(touched)}


@router.delete("/life-events/{event_id}")
def delete_life_event(event_id: str, db: Session = Depends(get_db)) -> dict[str, bool]:
    evt = db.get(PlanLifeEvent, event_id)
    if not evt:
        raise HTTPException(status_code=404, detail="Life event not found")
    db.delete(evt)
    db.commit()
    return {"deleted": True}


@router.get("/workouts/{workout_id}/session")
def get_strength_session(
    workout_id: str,
    equipment: Literal["bodyweight", "dumbbells", "gym"] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    if wo.category not in {"strength", "mobility"}:
        raise HTTPException(status_code=400, detail="Session studio is for strength or mobility workouts")

    profile = get_profile(db)
    week = db.get(PlanWeek, wo.week_id)
    wk_num = week.week_number if week else 1
    phase = week.phase if week else "build"
    eq_mode = equipment or getattr(profile, "strength_equipment", "dumbbells")

    spec = build_strength_or_mobility_spec(wo.category, wk_num, phase, eq_mode)
    history_map = get_exercise_history_map(db)

    existing_log = (
        db.query(StrengthLog)
        .filter(StrengthLog.planned_workout_id == wo.id)
        .order_by(StrengthLog.created_at.desc())
        .first()
    )
    existing_exercises: list[dict[str, Any]] = []
    if existing_log:
        try:
            existing_exercises = json.loads(existing_log.exercises_json or "[]")
        except json.JSONDecodeError:
            existing_exercises = []

    enriched = []
    for ex in spec["exercises"]:
        enriched.append({**ex, "history": history_map.get(ex["exercise_id"])})

    return {
        "workout_id": wo.id,
        "scheduled_date": wo.scheduled_date,
        "category": wo.category,
        "status": wo.status,
        "equipment_mode": eq_mode,
        "equipment_modes": EQUIPMENT_MODES,
        "template_key": spec["template_key"],
        "title": spec["title"],
        "subtitle": spec["subtitle"],
        "duration_min": spec["duration_min"],
        "exercises": enriched,
        "existing_log": {
            "id": existing_log.id,
            "equipment_mode": existing_log.equipment_mode,
            "duration_min": existing_log.duration_min,
            "rpe": existing_log.rpe,
            "notes": existing_log.notes,
            "exercises": existing_exercises,
        }
        if existing_log
        else None,
    }


@router.post("/workouts/{workout_id}/complete-strength")
def complete_strength_session(
    workout_id: str,
    payload: StrengthSessionCompleteRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    if wo.category not in {"strength", "mobility"}:
        raise HTTPException(status_code=400, detail="Workout is not a strength or mobility session")

    profile = get_profile(db)
    now_iso = utc_now_iso()
    sport = "mobility" if wo.category == "mobility" else "strength"
    dur_s = payload.duration_min * 60
    load = compute_activity_load(sport, dur_s, None, profile.max_hr, profile.resting_hr, payload.rpe)

    ex_dump = [ex.model_dump() for ex in payload.exercises]
    total_volume_kg = round(
        sum(
            float(s.weight_kg or 0.0) * int(s.reps or 0)
            for ex in payload.exercises
            for s in ex.sets
            if s.done and s.weight_kg and s.reps
        ),
        1,
    )
    completed_sets = sum(1 for ex in payload.exercises for s in ex.sets if s.done)

    # Create or update linked Activity so cross-sport load & ACWR stay accurate
    act = db.get(Activity, wo.matched_activity_id) if wo.matched_activity_id else None
    if act is None:
        act = Activity(
            id=new_id("act"),
            external_uid=f"strength-wo-{wo.id}",
            source="manual",
            sport_type=sport,
            is_running=False,
            is_indoor=True,
            name=wo.title,
            start_time=f"{wo.scheduled_date}T18:00:00+00:00",
            local_date=wo.scheduled_date,
            duration_s=dur_s,
            distance_m=0.0,
            training_load=load,
            rpe=payload.rpe,
            notes=payload.notes,
            matched_workout_id=wo.id,
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add(act)
        db.flush()
    else:
        act.duration_s = dur_s
        act.training_load = load
        act.rpe = payload.rpe
        act.notes = payload.notes
        act.updated_at = now_iso

    slog = db.query(StrengthLog).filter(StrengthLog.planned_workout_id == wo.id).first()
    if slog is None:
        slog = StrengthLog(
            id=new_id("slog"),
            planned_workout_id=wo.id,
            activity_id=act.id,
            local_date=wo.scheduled_date,
            category=wo.category,
            equipment_mode=payload.equipment_mode,
            template_key=payload.template_key or wo.category,
            duration_min=payload.duration_min,
            rpe=payload.rpe,
            exercises_json=json.dumps(ex_dump),
            notes=payload.notes,
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add(slog)
    else:
        slog.activity_id = act.id
        slog.equipment_mode = payload.equipment_mode
        slog.template_key = payload.template_key or slog.template_key
        slog.duration_min = payload.duration_min
        slog.rpe = payload.rpe
        slog.exercises_json = json.dumps(ex_dump)
        slog.notes = payload.notes
        slog.updated_at = now_iso

    wo.status = "completed"
    wo.matched_activity_id = act.id
    wo.updated_at = now_iso
    db.flush()

    recalculate_readiness_series(db, profile)
    evaluate_adaptations(db, profile)
    db.commit()

    return {
        "status": "completed",
        "strength_log_id": slog.id,
        "activity_id": act.id,
        "total_volume_kg": total_volume_kg,
        "completed_sets": completed_sets,
    }


@router.get("/strength/library")
def get_strength_library(
    equipment: Literal["bodyweight", "dumbbells", "gym"] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    profile = get_profile(db)
    eq = equipment or getattr(profile, "strength_equipment", "dumbbells")
    return {"equipment_mode": eq, "equipment_modes": EQUIPMENT_MODES, **list_library_templates(eq)}


@router.get("/strength/history")
def get_strength_history(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"exercises": list(get_exercise_history_map(db).values())}

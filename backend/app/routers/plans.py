"""Training plan generation, adjustment, Watch .FIT export, and life event endpoints."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import get_db
from ..engines.baseline import assess_baseline
from ..engines.intervals_icu import push_planned_workouts_to_intervals
from ..engines.plan_adjuster import apply_life_event, handle_workout_status, reconfigure_plan, reschedule_workout
from ..engines.plan_generator import PLAN_TYPE_SPECS, compute_goal_summary, generate_plan_bundle
from ..engines.vdot import training_paces
from ..engines.workout_export import workout_to_fit_bytes, workout_to_watch_card
from ..models import PlanLifeEvent, PlannedWorkout, TrainingPlan, new_id, utc_now_iso
from ..schemas import (
    LifeEventCreateRequest,
    PlanCreateRequest,
    PlanReconfigureRequest,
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


@router.post("/workouts/{workout_id}/reschedule")
async def reschedule_workout_endpoint(
    workout_id: str,
    payload: WorkoutRescheduleRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wo = db.get(PlannedWorkout, workout_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Workout not found")
    try:
        date.fromisoformat(payload.target_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid ISO target_date") from exc

    res = reschedule_workout(db, wo, payload.target_date, allow_swap=payload.allow_swap)
    db.commit()
    profile = get_profile(db)
    if profile.intervals_auto_sync and profile.intervals_api_key:
        try:
            await push_planned_workouts_to_intervals(db, profile)
        except Exception:
            pass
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

"""Shared router helpers and ORM serializers."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import seed_defaults
from ..engines.plan_generator import compute_goal_summary
from ..engines.vdot import hr_zones, predict_race_time, race_predictions, training_paces
from ..models import (
    Activity,
    AdaptationProposal,
    AthleteProfile,
    DailyReadiness,
    PlanLifeEvent,
    PlanWeek,
    PlannedWorkout,
    Shoe,
    TrainingPlan,
)


def get_profile(db: Session) -> AthleteProfile:
    profile = db.get(AthleteProfile, "default")
    if profile is None:
        seed_defaults(db)
        profile = db.get(AthleteProfile, "default")
    assert profile is not None
    return profile


def serialize_profile(profile: AthleteProfile) -> dict[str, Any]:
    settings = get_settings()
    return {
        "id": profile.id,
        "name": profile.name,
        "unit_system": profile.unit_system,
        "max_hr": profile.max_hr,
        "resting_hr": profile.resting_hr,
        "birth_year": profile.birth_year,
        "current_vdot": round(profile.current_vdot, 1),
        "vdot_source": profile.vdot_source,
        "easy_target_mode": profile.easy_target_mode,
        "treadmill_incline_pct": profile.treadmill_incline_pct,
        "strength_equipment": getattr(profile, "strength_equipment", "dumbbells"),
        "sleep_target_hours": round(float(getattr(profile, "sleep_target_hours", 7.5) or 7.5), 1),
        "intervals_athlete_id": profile.intervals_athlete_id,
        "intervals_configured": bool(profile.intervals_api_key.strip()),
        "intervals_auto_sync": profile.intervals_auto_sync,
        "intervals_auto_pull_minutes": getattr(profile, "intervals_auto_pull_minutes", 60),
        "intervals_sync_days": profile.intervals_sync_days,
        "ai_provider": profile.ai_provider,
        "ai_model": profile.ai_model,
        "ai_enabled": settings.ai_enabled,
        "encryption": {
            "enabled": True,
            "algorithm": "AES-256-GCM",
            "key_source": "HEALTH_ENCRYPTION_KEY" if settings.using_dedicated_encryption_key else "APP_PASSPHRASE",
        },
        "last_hae_webhook_at": profile.last_hae_webhook_at,
        "last_intervals_sync_at": profile.last_intervals_sync_at,
        "last_shortcut_sync_at": getattr(profile, "last_shortcut_sync_at", None),
        "hr_zones": hr_zones(profile.max_hr, profile.resting_hr),
        "training_paces": training_paces(profile.current_vdot),
        "race_predictions": race_predictions(profile.current_vdot),
    }


def serialize_workout(wo: PlannedWorkout) -> dict[str, Any]:
    try:
        steps = json.loads(wo.steps_json or "[]")
    except json.JSONDecodeError:
        steps = []
    return {
        "id": wo.id,
        "plan_id": wo.plan_id,
        "week_id": wo.week_id,
        "scheduled_date": wo.scheduled_date,
        "category": wo.category,
        "workout_type": wo.workout_type,
        "title": wo.title,
        "subtitle": wo.subtitle,
        "description": wo.description,
        "planned_distance_km": wo.planned_distance_km,
        "planned_duration_min": wo.planned_duration_min,
        "target_pace_sec_km": wo.target_pace_sec_km,
        "target_pace_fast_sec_km": wo.target_pace_fast_sec_km,
        "target_pace_slow_sec_km": wo.target_pace_slow_sec_km,
        "is_quality_session": wo.is_quality_session,
        "treadmill_mode": wo.treadmill_mode,
        "steps": steps,
        "status": wo.status,
        "matched_activity_id": wo.matched_activity_id,
        "intervals_synced_at": wo.intervals_synced_at,
    }


def serialize_plan(db: Session, plan: TrainingPlan) -> dict[str, Any]:
    weeks = (
        db.query(PlanWeek)
        .filter(PlanWeek.plan_id == plan.id)
        .order_by(PlanWeek.week_number.asc())
        .all()
    )
    workouts = (
        db.query(PlannedWorkout)
        .filter(PlannedWorkout.plan_id == plan.id)
        .order_by(PlannedWorkout.scheduled_date.asc())
        .all()
    )
    events = (
        db.query(PlanLifeEvent)
        .filter(PlanLifeEvent.plan_id == plan.id)
        .order_by(PlanLifeEvent.start_date.asc())
        .all()
    )
    by_week: dict[str, list[dict[str, Any]]] = {}
    for wo in workouts:
        by_week.setdefault(wo.week_id, []).append(serialize_workout(wo))

    return {
        "id": plan.id,
        "name": plan.name,
        "plan_type": plan.plan_type,
        "status": plan.status,
        "start_date": plan.start_date,
        "end_date": plan.end_date,
        "race_date": plan.race_date,
        "target_distance_m": plan.target_distance_m,
        "target_time_s": plan.target_time_s,
        "baseline_vdot": plan.baseline_vdot,
        "current_vdot": plan.current_vdot,
        "predicted_race_time_s": plan.predicted_race_time_s or predict_race_time(plan.current_vdot, plan.target_distance_m),
        "goal_summary": compute_goal_summary(plan),
        "days_per_week": plan.days_per_week,
        "available_weekdays": json.loads(plan.available_weekdays_json or "[]"),
        "long_run_weekday": plan.long_run_weekday,
        "difficulty": plan.difficulty,
        "volume_progression": plan.volume_progression,
        "starting_weekly_km": plan.starting_weekly_km,
        "peak_weekly_km": plan.peak_weekly_km,
        "terrain": plan.terrain,
        "include_strength": plan.include_strength,
        "include_mobility": plan.include_mobility,
        "weeks": [
            {
                "id": w.id,
                "week_number": w.week_number,
                "start_date": w.start_date,
                "end_date": w.end_date,
                "phase": w.phase,
                "target_volume_km": w.target_volume_km,
                "is_deload": w.is_deload,
                "notes": w.notes,
                "workouts": by_week.get(w.id, []),
            }
            for w in weeks
        ],
        "life_events": [
            {
                "id": ev.id,
                "event_type": ev.event_type,
                "title": ev.title,
                "start_date": ev.start_date,
                "end_date": ev.end_date,
                "distance_m": ev.distance_m,
                "priority": ev.priority,
                "notes": ev.notes,
            }
            for ev in events
        ],
    }


def compute_hr_zones_breakdown(
    hr_series: list[float],
    duration_s: int,
    max_hr: int,
    resting_hr: int,
) -> list[dict[str, Any]]:
    """Bucket a heart-rate sample series into Z1-Z5 Karvonen zones."""
    vals = [float(v) for v in hr_series if isinstance(v, (int, float)) and v > 0]
    if len(vals) < 3:
        return []

    zones = hr_zones(max_hr, resting_hr)
    counts = [0, 0, 0, 0, 0]
    for bpm in vals:
        if bpm < float(zones[1]["min_bpm"]):
            counts[0] += 1
        elif bpm < float(zones[2]["min_bpm"]):
            counts[1] += 1
        elif bpm < float(zones[3]["min_bpm"]):
            counts[2] += 1
        elif bpm < float(zones[4]["min_bpm"]):
            counts[3] += 1
        else:
            counts[4] += 1

    total = len(vals)
    dur_total = max(0, int(duration_s or 0))
    return [
        {
            "zone": zones[i]["zone"],
            "name": zones[i]["name"],
            "min_bpm": zones[i]["min_bpm"],
            "max_bpm": zones[i]["max_bpm"],
            "pct": round(100.0 * counts[i] / total, 1),
            "seconds": int(round(dur_total * counts[i] / total)),
        }
        for i in range(5)
    ]


def serialize_activity(
    act: Activity,
    profile: AthleteProfile | None = None,
    matched_workout: PlannedWorkout | None = None,
) -> dict[str, Any]:
    try:
        splits = json.loads(act.splits_json or "[]")
    except json.JSONDecodeError:
        splits = []
    try:
        laps = json.loads(getattr(act, "laps_json", "[]") or "[]")
    except json.JSONDecodeError:
        laps = []
    try:
        hr_series = json.loads(act.hr_series_json or "[]")
    except json.JSONDecodeError:
        hr_series = []

    zones_breakdown = (
        compute_hr_zones_breakdown(hr_series, act.duration_s, profile.max_hr, profile.resting_hr)
        if profile is not None
        else []
    )
    matched_summary = (
        {
            "id": matched_workout.id,
            "title": matched_workout.title,
            "workout_type": matched_workout.workout_type,
            "scheduled_date": matched_workout.scheduled_date,
            "planned_distance_km": matched_workout.planned_distance_km,
            "planned_duration_min": matched_workout.planned_duration_min,
            "target_pace_sec_km": matched_workout.target_pace_sec_km,
            "target_pace_fast_sec_km": matched_workout.target_pace_fast_sec_km,
            "target_pace_slow_sec_km": matched_workout.target_pace_slow_sec_km,
        }
        if matched_workout is not None
        else None
    )

    return {
        "id": act.id,
        "external_uid": act.external_uid,
        "source": act.source,
        "sport_type": act.sport_type,
        "is_running": act.is_running,
        "is_indoor": act.is_indoor,
        "name": act.name,
        "start_time": act.start_time,
        "local_date": act.local_date,
        "duration_s": act.duration_s,
        "distance_m": act.distance_m,
        "avg_pace_sec_km": act.avg_pace_sec_km,
        "avg_hr": act.avg_hr,
        "max_hr": act.max_hr,
        "active_kcal": act.active_kcal,
        "elevation_gain_m": act.elevation_gain_m,
        "avg_cadence": act.avg_cadence,
        "splits": splits,
        "laps": laps,
        "hr_series": hr_series,
        "hr_zones_breakdown": zones_breakdown,
        "training_load": act.training_load,
        "rpe": act.rpe,
        "feel": act.feel,
        "soreness_score": act.soreness_score,
        "notes": act.notes,
        "shoe_id": act.shoe_id,
        "matched_workout_id": act.matched_workout_id,
        "matched_workout": matched_summary,
        "compliance_score": act.compliance_score,
        "pace_delta_pct": act.pace_delta_pct,
        "ai_debrief": act.ai_debrief,
    }


def serialize_proposal(prop: AdaptationProposal) -> dict[str, Any]:
    try:
        rationale = json.loads(prop.rationale_json or "{}")
    except json.JSONDecodeError:
        rationale = {}
    try:
        changes = json.loads(prop.changes_json or "{}")
    except json.JSONDecodeError:
        changes = {}
    return {
        "id": prop.id,
        "plan_id": prop.plan_id,
        "proposal_type": prop.proposal_type,
        "status": prop.status,
        "title": prop.title,
        "summary": prop.summary,
        "rationale": rationale,
        "changes": changes,
        "old_vdot": prop.old_vdot,
        "new_vdot": prop.new_vdot,
        "created_at": prop.created_at,
        "resolved_at": prop.resolved_at,
    }


def serialize_shoe(shoe: Shoe) -> dict[str, Any]:
    total_km = round(shoe.initial_km + shoe.logged_km, 1)
    pct = round(min(100.0, (total_km / max(1.0, shoe.max_km)) * 100.0), 1)
    return {
        "id": shoe.id,
        "name": shoe.name,
        "brand": shoe.brand,
        "model": shoe.model,
        "initial_km": shoe.initial_km,
        "logged_km": shoe.logged_km,
        "total_km": total_km,
        "max_km": shoe.max_km,
        "wear_pct": pct,
        "needs_replacement": total_km >= shoe.max_km * 0.9,
        "is_default": shoe.is_default,
        "retired": shoe.retired,
        "notes": shoe.notes,
    }


def serialize_readiness(
    row: DailyReadiness | None,
    breakdown: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if row is None:
        return {
            "date": None,
            "hrv_ms": None,
            "resting_hr": None,
            "sleep_hours": None,
            "sleep_score": None,
            "vo2_max": None,
            "body_weight_kg": None,
            "running_load": 0.0,
            "cross_sport_load": 0.0,
            "total_load": 0.0,
            "acute_load": 0.0,
            "chronic_load": 20.0,
            "acwr": 1.0,
            "readiness_score": 80.0,
            "readiness_status": "optimal",
            "soreness_score": None,
            "energy_score": None,
            "notes": "",
            "breakdown": breakdown or [],
        }
    return {
        "date": row.date,
        "hrv_ms": row.hrv_ms,
        "resting_hr": row.resting_hr,
        "sleep_hours": row.sleep_hours,
        "sleep_score": getattr(row, "sleep_score", None),
        "vo2_max": row.vo2_max,
        "body_weight_kg": row.body_weight_kg,
        "running_load": row.running_load,
        "cross_sport_load": row.cross_sport_load,
        "total_load": row.total_load,
        "acute_load": row.acute_load,
        "chronic_load": row.chronic_load,
        "acwr": row.acwr,
        "readiness_score": row.readiness_score,
        "readiness_status": row.readiness_status,
        "soreness_score": row.soreness_score,
        "energy_score": row.energy_score,
        "notes": row.notes or "",
        "breakdown": breakdown if breakdown is not None else getattr(row, "_breakdown", []),
    }

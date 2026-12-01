"""Dashboard, analytics, and Scriptable widget endpoints."""

from __future__ import annotations

from datetime import date, timedelta
import hashlib
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import get_db
from ..engines.baseline import assess_baseline
from ..engines.readiness import compute_sleep_summary, recalculate_readiness_series
from ..engines.vdot import KM_TO_MI, format_duration, predict_race_time
from ..models import (
    Activity,
    AdaptationProposal,
    AthleteProfile,
    DailyReadiness,
    PlanWeek,
    PlannedWorkout,
    Shoe,
    StrengthLog,
    TrainingPlan,
)
from ..schemas import WidgetNextWorkout, WidgetSummaryResponse
from . import (
    get_profile,
    serialize_activity,
    serialize_plan,
    serialize_profile,
    serialize_proposal,
    serialize_readiness,
    serialize_shoe,
    serialize_workout,
)

router = APIRouter(prefix="/api/v1", tags=["dashboard"], dependencies=[Depends(require_auth)])


def compute_state_version(db: Session, profile: AthleteProfile) -> str:
    """Fast metadata digest across unencrypted counts/timestamps for UI live-refresh polling."""
    act_agg = db.query(func.count(Activity.id), func.max(Activity.updated_at)).one()
    ready_agg = db.query(func.count(DailyReadiness.date), func.max(DailyReadiness.updated_at)).one()
    wo_agg = db.query(func.count(PlannedWorkout.id), func.max(PlannedWorkout.updated_at)).one()
    plan_agg = db.query(func.count(TrainingPlan.id), func.max(TrainingPlan.updated_at)).one()
    prop_agg = db.query(
        func.count(AdaptationProposal.id),
        func.max(AdaptationProposal.resolved_at),
        func.max(AdaptationProposal.created_at),
    ).one()
    shoe_agg = db.query(func.count(Shoe.id), func.max(Shoe.updated_at)).one()
    slog_agg = db.query(func.count(StrengthLog.id), func.max(StrengthLog.updated_at)).one()

    parts = [
        date.today().isoformat(),
        profile.updated_at or "",
        profile.last_intervals_sync_at or "",
        profile.last_shortcut_sync_at or "",
        profile.last_hae_webhook_at or "",
        *[str(x or "") for row in (act_agg, ready_agg, wo_agg, plan_agg, prop_agg, shoe_agg, slog_agg) for x in row],
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


@router.get("/state-version")
def get_state_version(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    return {
        "version": compute_state_version(db, profile),
        "last_sync_at": profile.last_intervals_sync_at or profile.last_shortcut_sync_at,
        "server_date": date.today().isoformat(),
    }


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    latest_r = recalculate_readiness_series(db, profile, days=45)
    db.commit()

    today = date.today()
    today_iso = today.isoformat()
    week_monday = today - timedelta(days=today.weekday())
    week_sunday = week_monday + timedelta(days=6)

    active_plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()

    today_workouts: list[dict[str, Any]] = []
    next_workout: dict[str, Any] | None = None
    current_week: dict[str, Any] | None = None
    plan_summary: dict[str, Any] | None = None

    if active_plan:
        plan_summary = serialize_plan(db, active_plan)
        today_rows = (
            db.query(PlannedWorkout)
            .filter(PlannedWorkout.plan_id == active_plan.id, PlannedWorkout.scheduled_date == today_iso)
            .order_by(PlannedWorkout.category.asc())
            .all()
        )
        today_workouts = [serialize_workout(w) for w in today_rows]

        nxt = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == active_plan.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category.in_(["run", "race"]),
            )
            .order_by(PlannedWorkout.scheduled_date.asc())
            .first()
        )
        if nxt:
            next_workout = serialize_workout(nxt)

        cw = (
            db.query(PlanWeek)
            .filter(
                PlanWeek.plan_id == active_plan.id,
                PlanWeek.start_date <= today_iso,
                PlanWeek.end_date >= today_iso,
            )
            .first()
        )
        if cw:
            current_week = {
                "week_number": cw.week_number,
                "phase": cw.phase,
                "target_volume_km": cw.target_volume_km,
                "start_date": cw.start_date,
                "end_date": cw.end_date,
            }

    week_runs = (
        db.query(Activity)
        .filter(
            Activity.is_running == True,  # noqa: E712
            Activity.local_date >= week_monday.isoformat(),
            Activity.local_date <= week_sunday.isoformat(),
        )
        .all()
    )
    weekly_done_km = round(sum(a.distance_m for a in week_runs) / 1000.0, 2)
    weekly_target_km = (
        current_week["target_volume_km"]
        if current_week
        else (active_plan.starting_weekly_km if active_plan else 25.0)
    )

    days_to_race = None
    if active_plan and active_plan.race_date:
        days_to_race = max(0, (date.fromisoformat(active_plan.race_date) - today).days)

    pending_props = (
        db.query(AdaptationProposal)
        .filter(AdaptationProposal.status == "pending")
        .order_by(AdaptationProposal.created_at.desc())
        .all()
    )
    recent_acts = (
        db.query(Activity)
        .order_by(Activity.local_date.desc(), Activity.start_time.desc())
        .limit(12)
        .all()
    )
    shoes = db.query(Shoe).order_by(Shoe.retired.asc(), Shoe.is_default.desc()).all()
    sleep_summary = compute_sleep_summary(db, profile, days=14)
    state_version = compute_state_version(db, profile)

    return {
        "today": today_iso,
        "state_version": state_version,
        "profile": serialize_profile(profile),
        "plan": plan_summary,
        "current_week": current_week,
        "today_workouts": today_workouts,
        "next_workout": next_workout,
        "weekly_done_km": weekly_done_km,
        "weekly_target_km": round(float(weekly_target_km), 1),
        "days_to_race": days_to_race,
        "readiness": serialize_readiness(latest_r),
        "sleep_summary": sleep_summary,
        "pending_proposals": [serialize_proposal(p) for p in pending_props],
        "recent_activities": [serialize_activity(a) for a in recent_acts],
        "shoes": [serialize_shoe(s) for s in shoes],
    }


@router.get("/analytics")
def get_analytics(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    latest_r = recalculate_readiness_series(db, profile, days=45)
    db.commit()
    today = date.today()
    cutoff_84 = (today - timedelta(days=84)).isoformat()

    readiness_rows = (
        db.query(DailyReadiness)
        .filter(DailyReadiness.date >= (today - timedelta(days=42)).isoformat())
        .order_by(DailyReadiness.date.asc())
        .all()
    )

    acts = (
        db.query(Activity)
        .filter(Activity.local_date >= cutoff_84)
        .order_by(Activity.local_date.asc())
        .all()
    )

    # Weekly running km + running load vs cross-sport load over past 12 weeks
    weekly_buckets: dict[str, dict[str, Any]] = {}
    for w_idx in range(11, -1, -1):
        wk_mon = today - timedelta(days=today.weekday() + w_idx * 7)
        key = wk_mon.isoformat()
        weekly_buckets[key] = {
            "week_start": key,
            "running_km": 0.0,
            "running_load": 0.0,
            "cross_sport_load": 0.0,
            "run_count": 0,
            "cross_count": 0,
        }

    for act in acts:
        ad = date.fromisoformat(act.local_date)
        wk_mon = (ad - timedelta(days=ad.weekday())).isoformat()
        if wk_mon in weekly_buckets:
            b = weekly_buckets[wk_mon]
            if act.is_running:
                b["running_km"] = round(b["running_km"] + act.distance_m / 1000.0, 2)
                b["running_load"] = round(b["running_load"] + act.training_load, 1)
                b["run_count"] += 1
            else:
                b["cross_sport_load"] = round(b["cross_sport_load"] + act.training_load, 1)
                b["cross_count"] += 1

    baseline = assess_baseline(db, profile)
    sleep_summary = compute_sleep_summary(db, profile, days=30)
    return {
        "profile": serialize_profile(profile),
        "baseline": baseline,
        "weekly_series": list(weekly_buckets.values()),
        "readiness_series": [serialize_readiness(r) for r in readiness_rows],
        "readiness_breakdown": getattr(latest_r, "_breakdown", []),
        "sleep_summary": sleep_summary,
        "shoes": [serialize_shoe(s) for s in db.query(Shoe).order_by(Shoe.retired.asc()).all()],
    }


@router.get("/widget-summary", response_model=WidgetSummaryResponse)
def widget_summary(db: Session = Depends(get_db)) -> WidgetSummaryResponse:
    profile = get_profile(db)
    latest_r = db.query(DailyReadiness).order_by(DailyReadiness.date.desc()).first()
    plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()

    today = date.today()
    today_iso = today.isoformat()
    wk_mon = (today - timedelta(days=today.weekday())).isoformat()
    wk_sun = (today - timedelta(days=today.weekday()) + timedelta(days=6)).isoformat()

    week_runs = (
        db.query(Activity)
        .filter(Activity.is_running == True, Activity.local_date >= wk_mon, Activity.local_date <= wk_sun)  # noqa: E712
        .all()
    )
    done_km = sum(a.distance_m for a in week_runs) / 1000.0
    factor = 1.0 / KM_TO_MI if profile.unit_system == "mi" else 1.0

    target_km = 25.0
    days_to_race = None
    pred_lbl = "—"
    next_wo_out = None

    if plan:
        cw = (
            db.query(PlanWeek)
            .filter(PlanWeek.plan_id == plan.id, PlanWeek.start_date <= today_iso, PlanWeek.end_date >= today_iso)
            .first()
        )
        target_km = cw.target_volume_km if cw else plan.starting_weekly_km
        if plan.race_date:
            days_to_race = max(0, (date.fromisoformat(plan.race_date) - today).days)
        pred_s = plan.predicted_race_time_s or predict_race_time(plan.current_vdot, plan.target_distance_m)
        pred_lbl = format_duration(pred_s)

        nxt = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category.in_(["run", "race"]),
            )
            .order_by(PlannedWorkout.scheduled_date.asc())
            .first()
        )
        if nxt:
            dist_disp = round(nxt.planned_distance_km * factor, 1)
            pace_sec = (
                int(round(nxt.target_pace_sec_km * KM_TO_MI))
                if (nxt.target_pace_sec_km and profile.unit_system == "mi")
                else nxt.target_pace_sec_km
            )
            d_obj = date.fromisoformat(nxt.scheduled_date)
            d_lbl = "TODAY" if nxt.scheduled_date == today_iso else ("TOMORROW" if nxt.scheduled_date == (today + timedelta(days=1)).isoformat() else d_obj.strftime("%a %d %b").upper())
            next_wo_out = WidgetNextWorkout(
                id=nxt.id,
                title=nxt.title,
                workout_type=nxt.workout_type,
                date=nxt.scheduled_date,
                date_label=d_lbl,
                dist_label=f"{dist_disp} {profile.unit_system}",
                target_pace_sec=pace_sec,
            )

    pending_cnt = db.query(AdaptationProposal).filter(AdaptationProposal.status == "pending").count()

    return WidgetSummaryResponse(
        unit_system=profile.unit_system,
        plan_name=plan.name if plan else "StrideForge",
        days_to_race=days_to_race,
        predicted_race_label=pred_lbl,
        weekly_done_dist=round(done_km * factor, 1),
        weekly_target_dist=round(target_km * factor, 1),
        readiness_score=round(latest_r.readiness_score, 1) if latest_r else 80.0,
        readiness_status=latest_r.readiness_status if latest_r else "optimal",
        acwr=round(latest_r.acwr, 2) if latest_r else 1.0,
        pending_adaptations=pending_cnt,
        next_workout=next_wo_out,
    )

"""Apple Health webhooks, file imports, Intervals.icu sync, Shortcuts, Settings & Backups."""

from __future__ import annotations

from datetime import date
import io
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import backup_database, get_db
from ..engines.adaptation import evaluate_adaptations, match_activity_to_workout
from ..engines.importers import (
    ingest_activities_and_metrics,
    parse_apple_health_xml_stream,
    parse_apple_health_zip,
    parse_fit_activity_bytes,
    parse_gpx_bytes,
    parse_health_auto_export,
)
from ..engines.intervals_icu import pull_from_intervals, push_planned_workouts_to_intervals, test_intervals_connection
from ..engines.plan_generator import repace_future_workouts
from ..engines.readiness import compute_activity_load, recalculate_readiness_series
from ..engines.vdot import format_pace
from ..models import Activity, TrainingPlan, new_id, utc_now_iso
from ..schemas import IntervalsTestRequest, ProfileSettingsUpdate, ShortcutRunRequest
from . import get_profile, serialize_profile

router = APIRouter(prefix="/api/v1", tags=["integrations"], dependencies=[Depends(require_auth)])


@router.post("/ingest/health-auto-export")
def ingest_health_auto_export(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    activities, metrics = parse_health_auto_export(payload)
    res = ingest_activities_and_metrics(db, activities, metrics, profile)
    profile.last_hae_webhook_at = utc_now_iso()
    db.commit()
    return {"status": "ok", **res}


@router.post("/ingest/apple-health-export")
async def ingest_apple_health_export(
    file: UploadFile = File(...),
    lookback_days: int = Query(default=365, ge=7, le=3650),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    profile = get_profile(db)
    raw = await file.read()
    fname = (file.filename or "").lower()
    try:
        if fname.endswith(".zip"):
            activities, metrics = parse_apple_health_zip(raw, lookback_days=lookback_days)
        elif fname.endswith(".xml"):
            activities, metrics = parse_apple_health_xml_stream(io.BytesIO(raw), lookback_days=lookback_days)
        else:
            raise HTTPException(status_code=400, detail="Please upload an Apple Health export.zip or export.xml file")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    res = ingest_activities_and_metrics(db, activities, metrics, profile)
    return {"status": "ok", "parsed_workouts": len(activities), "parsed_metric_days": len(metrics), **res}


@router.post("/ingest/activity-file")
async def ingest_activity_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    profile = get_profile(db)
    raw = await file.read()
    fname = (file.filename or "activity.gpx").lower()
    try:
        if fname.endswith(".gpx"):
            activities = parse_gpx_bytes(raw, filename=file.filename or "run.gpx")
        elif fname.endswith(".fit"):
            activities = parse_fit_activity_bytes(raw, filename=file.filename or "run.fit")
        else:
            raise HTTPException(status_code=400, detail="Supported formats: .gpx and .fit")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse activity file: {exc}") from exc

    res = ingest_activities_and_metrics(db, activities, [], profile)
    return {"status": "ok", **res}


@router.post("/shortcuts/log-run")
def shortcut_log_run(payload: ShortcutRunRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    today_iso = date.today().isoformat()
    dur_s = int(round(payload.duration_min * 60.0))
    dist_m = round(payload.distance_km * 1000.0, 1)
    avg_pace = dur_s / payload.distance_km
    load = compute_activity_load("running", dur_s, payload.avg_hr, profile.max_hr, profile.resting_hr, payload.rpe)
    now_iso = utc_now_iso()

    act = Activity(
        id=new_id("act"),
        external_uid=f"shortcut-{new_id()}",
        source="shortcut",
        sport_type="running",
        is_running=True,
        is_indoor=payload.is_indoor,
        name=payload.name,
        start_time=now_iso,
        local_date=today_iso,
        duration_s=dur_s,
        distance_m=dist_m,
        avg_pace_sec_km=round(avg_pace, 1),
        avg_hr=payload.avg_hr,
        training_load=load,
        rpe=payload.rpe,
        feel=payload.feel,
        soreness_score=payload.soreness_score,
        notes=payload.notes,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(act)
    db.flush()

    wo = match_activity_to_workout(db, act, profile)
    latest_r = recalculate_readiness_series(db, profile)
    props = evaluate_adaptations(db, profile)
    db.commit()

    pace_txt = format_pace(avg_pace, profile.unit_system)
    msg = f"Logged {payload.distance_km:.2f} km @ {pace_txt} · Readiness {latest_r.readiness_score:.0f}/100"
    if wo:
        msg += f" · Matched {wo.title}"
    return {"status": "ok", "activity_id": act.id, "message": msg, "new_proposals": len(props)}


@router.get("/settings")
def get_settings_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return serialize_profile(get_profile(db))


@router.put("/settings")
def update_settings_endpoint(payload: ProfileSettingsUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    vdot_changed = False
    for field, val in payload.model_dump(exclude_none=True).items():
        if field == "current_vdot" and abs(float(val) - profile.current_vdot) >= 0.05:
            vdot_changed = True
            profile.vdot_source = "manual"
        setattr(profile, field, val)
    profile.updated_at = utc_now_iso()

    if vdot_changed:
        plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
        if plan:
            repace_future_workouts(db, plan, profile.current_vdot, profile)

    db.commit()
    return serialize_profile(profile)


@router.post("/integrations/intervals/test")
async def intervals_test(payload: IntervalsTestRequest) -> dict[str, Any]:
    return await test_intervals_connection(payload.athlete_id, payload.api_key)


@router.post("/integrations/intervals/sync")
async def intervals_sync(
    pull: bool = Query(default=True),
    push: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    profile = get_profile(db)
    if not profile.intervals_api_key.strip():
        raise HTTPException(status_code=400, detail="Intervals.icu API key is not configured in Settings")

    pull_res: dict[str, Any] = {}
    push_res: dict[str, Any] = {}
    try:
        if pull:
            pull_res = await pull_from_intervals(db, profile)
        if push:
            push_res = await push_planned_workouts_to_intervals(db, profile)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Intervals.icu sync failed: {exc}") from exc

    return {"status": "ok", "pull": pull_res, "push": push_res}


@router.post("/backup")
def trigger_backup() -> dict[str, str]:
    path = backup_database()
    return {"status": "ok", "backup_file": path.name if path else "none"}

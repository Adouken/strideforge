"""Activities and running shoe rotation endpoints."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
import httpx
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import get_db
from ..engines.adaptation import evaluate_adaptations, match_activity_to_workout
from ..engines.importers import normalize_sport_type
from ..engines.intervals_icu import refresh_activity_from_intervals
from ..engines.readiness import compute_activity_load, recalculate_readiness_series
from ..models import Activity, PlannedWorkout, Shoe, new_id, utc_now_iso
from ..schemas import ActivityCreateRequest, ActivityUpdateRequest, ShoeCreateRequest, ShoeUpdateRequest
from . import get_profile, serialize_activity, serialize_shoe

router = APIRouter(prefix="/api/v1", tags=["activities"], dependencies=[Depends(require_auth)])


@router.get("/activities")
def list_activities(
    limit: int = Query(default=50, ge=1, le=300),
    sport: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = db.query(Activity)
    if sport == "running":
        q = q.filter(Activity.is_running == True)  # noqa: E712
    elif sport == "cross":
        q = q.filter(Activity.is_running == False)  # noqa: E712
    rows = q.order_by(Activity.local_date.desc(), Activity.start_time.desc()).limit(limit).all()
    return [serialize_activity(a) for a in rows]


@router.get("/activities/{activity_id}")
def get_activity_detail(activity_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    act = db.get(Activity, activity_id)
    if not act:
        raise HTTPException(status_code=404, detail="Activity not found")
    profile = get_profile(db)
    matched_wo = db.get(PlannedWorkout, act.matched_workout_id) if act.matched_workout_id else None
    return serialize_activity(act, profile=profile, matched_workout=matched_wo)


@router.post("/activities/{activity_id}/refresh-telemetry")
async def refresh_activity_telemetry_endpoint(activity_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    act = db.get(Activity, activity_id)
    if not act:
        raise HTTPException(status_code=404, detail="Activity not found")
    profile = get_profile(db)
    if not act.external_uid.startswith("icu-"):
        raise HTTPException(status_code=400, detail="Only Intervals.icu synced activities support telemetry refresh")
    if not profile.intervals_api_key.strip():
        raise HTTPException(status_code=400, detail="Intervals.icu API key is not configured")

    try:
        await refresh_activity_from_intervals(db, act, profile)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (httpx.HTTPError, Exception) as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch Intervals.icu streams: {exc}") from exc

    matched_wo = db.get(PlannedWorkout, act.matched_workout_id) if act.matched_workout_id else None
    return serialize_activity(act, profile=profile, matched_workout=matched_wo)


@router.post("/activities", status_code=status.HTTP_201_CREATED)
def create_activity(payload: ActivityCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    sport_type, is_running = normalize_sport_type(payload.sport_type)
    local_date = payload.local_date or date.today().isoformat()
    start_time = payload.start_time or f"{local_date}T08:00:00+00:00"
    dur_s = int(round(payload.duration_min * 60.0))
    dist_m = round(payload.distance_km * 1000.0, 1)
    avg_pace = (dur_s / payload.distance_km) if is_running and payload.distance_km > 0.1 else None

    load = compute_activity_load(
        sport_type,
        dur_s,
        payload.avg_hr,
        profile.max_hr,
        profile.resting_hr,
        payload.rpe,
    )
    now_iso = utc_now_iso()
    act = Activity(
        id=new_id("act"),
        external_uid=f"manual-{new_id()}",
        source="manual",
        sport_type=sport_type,
        is_running=is_running,
        is_indoor=payload.is_indoor,
        name=payload.name,
        start_time=start_time,
        local_date=local_date,
        duration_s=dur_s,
        distance_m=dist_m,
        avg_pace_sec_km=round(avg_pace, 1) if avg_pace else None,
        avg_hr=payload.avg_hr,
        max_hr=payload.max_hr,
        elevation_gain_m=payload.elevation_gain_m,
        training_load=load,
        rpe=payload.rpe,
        feel=payload.feel,
        soreness_score=payload.soreness_score,
        shoe_id=payload.shoe_id,
        notes=payload.notes,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(act)
    db.flush()

    if payload.matched_workout_id:
        wo = db.get(PlannedWorkout, payload.matched_workout_id)
        if wo:
            wo.status = "completed"
            wo.matched_activity_id = act.id
            wo.updated_at = now_iso
            act.matched_workout_id = wo.id
    elif is_running:
        match_activity_to_workout(db, act, profile)

    if act.shoe_id and payload.matched_workout_id:
        shoe = db.get(Shoe, act.shoe_id)
        if shoe:
            shoe.logged_km = round(shoe.logged_km + payload.distance_km, 2)
            shoe.updated_at = now_iso

    recalculate_readiness_series(db, profile)
    evaluate_adaptations(db, profile)
    db.commit()
    return serialize_activity(act)


@router.patch("/activities/{activity_id}")
def update_activity(
    activity_id: str,
    payload: ActivityUpdateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    act = db.get(Activity, activity_id)
    if not act:
        raise HTTPException(status_code=404, detail="Activity not found")

    profile = get_profile(db)
    now_iso = utc_now_iso()

    if payload.name is not None:
        act.name = payload.name
    if payload.rpe is not None:
        act.rpe = payload.rpe
    if payload.feel is not None:
        act.feel = payload.feel
    if payload.soreness_score is not None:
        act.soreness_score = payload.soreness_score
    if payload.notes is not None:
        act.notes = payload.notes
    if payload.is_indoor is not None:
        act.is_indoor = payload.is_indoor

    if payload.shoe_id is not None and payload.shoe_id != act.shoe_id:
        dist_km = act.distance_m / 1000.0
        if act.shoe_id:
            old_shoe = db.get(Shoe, act.shoe_id)
            if old_shoe:
                old_shoe.logged_km = round(max(0.0, old_shoe.logged_km - dist_km), 2)
                old_shoe.updated_at = now_iso
        if payload.shoe_id:
            new_shoe = db.get(Shoe, payload.shoe_id)
            if new_shoe:
                new_shoe.logged_km = round(new_shoe.logged_km + dist_km, 2)
                new_shoe.updated_at = now_iso
        act.shoe_id = payload.shoe_id or None

    if payload.matched_workout_id is not None:
        wo = db.get(PlannedWorkout, payload.matched_workout_id)
        if wo:
            wo.status = "completed"
            wo.matched_activity_id = act.id
            wo.updated_at = now_iso
            act.matched_workout_id = wo.id

    act.training_load = compute_activity_load(
        act.sport_type, act.duration_s, act.avg_hr, profile.max_hr, profile.resting_hr, act.rpe
    )
    act.updated_at = now_iso
    recalculate_readiness_series(db, profile)
    evaluate_adaptations(db, profile)
    db.commit()
    return serialize_activity(act)


@router.delete("/activities/{activity_id}")
def delete_activity(activity_id: str, db: Session = Depends(get_db)) -> dict[str, bool]:
    act = db.get(Activity, activity_id)
    if not act:
        raise HTTPException(status_code=404, detail="Activity not found")

    now_iso = utc_now_iso()
    if act.shoe_id and act.is_running:
        shoe = db.get(Shoe, act.shoe_id)
        if shoe:
            shoe.logged_km = round(max(0.0, shoe.logged_km - act.distance_m / 1000.0), 2)
            shoe.updated_at = now_iso

    if act.matched_workout_id:
        wo = db.get(PlannedWorkout, act.matched_workout_id)
        if wo and wo.matched_activity_id == act.id:
            wo.matched_activity_id = None
            wo.status = "scheduled"
            wo.updated_at = now_iso

    db.delete(act)
    db.flush()
    recalculate_readiness_series(db, get_profile(db))
    db.commit()
    return {"deleted": True}


@router.get("/shoes")
def list_shoes(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.query(Shoe).order_by(Shoe.retired.asc(), Shoe.is_default.desc(), Shoe.name.asc()).all()
    return [serialize_shoe(s) for s in rows]


@router.post("/shoes", status_code=status.HTTP_201_CREATED)
def create_shoe(payload: ShoeCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    now_iso = utc_now_iso()
    if payload.is_default:
        for s in db.query(Shoe).all():
            s.is_default = False
            s.updated_at = now_iso

    shoe = Shoe(
        id=new_id("shoe"),
        name=payload.name,
        brand=payload.brand,
        model=payload.model,
        initial_km=payload.initial_km,
        logged_km=0.0,
        max_km=payload.max_km,
        is_default=payload.is_default,
        retired=False,
        notes=payload.notes,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(shoe)
    db.commit()
    return serialize_shoe(shoe)


@router.patch("/shoes/{shoe_id}")
def update_shoe(shoe_id: str, payload: ShoeUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    shoe = db.get(Shoe, shoe_id)
    if not shoe:
        raise HTTPException(status_code=404, detail="Shoe not found")
    now_iso = utc_now_iso()
    if payload.is_default:
        for s in db.query(Shoe).all():
            s.is_default = False
            s.updated_at = now_iso
    for field in ("name", "brand", "model", "initial_km", "max_km", "is_default", "retired", "notes"):
        val = getattr(payload, field)
        if val is not None:
            setattr(shoe, field, val)
    shoe.updated_at = now_iso
    db.commit()
    return serialize_shoe(shoe)


@router.delete("/shoes/{shoe_id}")
def delete_shoe(shoe_id: str, db: Session = Depends(get_db)) -> dict[str, bool]:
    shoe = db.get(Shoe, shoe_id)
    if not shoe:
        raise HTTPException(status_code=404, detail="Shoe not found")
    db.delete(shoe)
    db.commit()
    return {"deleted": True}

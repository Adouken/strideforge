"""Apple Health webhooks, file imports, Intervals.icu sync, Shortcuts, Settings & Backups."""

from __future__ import annotations

from datetime import date
import io
import re
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import backup_database, get_db
from ..engines.adaptation import evaluate_adaptations, match_activity_to_workout
from ..engines.importers import (
    ingest_activities_and_metrics,
    normalize_sport_type,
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
from ..models import Activity, DailyReadiness, TrainingPlan, new_id, utc_now_iso
from ..schemas import HealthCheckinRequest, IntervalsTestRequest, ProfileSettingsUpdate, ShortcutRunRequest
from . import get_profile, serialize_profile, serialize_readiness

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


_BLANK_STRINGS = {"", "null", "none", "n/a", "na", "--", "undefined"}


def _parse_flexible_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    txt = str(val).strip()
    if txt.lower() in _BLANK_STRINGS:
        return None
    m = re.search(r"[-+]?\d+(?:\.\d+)?", txt.replace(",", "."))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _parse_flexible_int(val: Any, low: int, high: int) -> int | None:
    num = _parse_flexible_float(val)
    if num is None:
        return None
    return max(low, min(high, int(round(num))))


def _parse_sleep_hours(val: Any, assume_minutes: bool = False) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        if num <= 0:
            return None
        if assume_minutes or (24.0 < num <= 1440.0):
            hrs = num / 60.0
        elif num > 1440.0:
            hrs = num / 3600.0
        else:
            hrs = num
        return round(hrs, 2) if 0.0 < hrs <= 24.0 else None

    txt = str(val).strip().lower()
    if txt in _BLANK_STRINGS:
        return None
    hm_words = re.match(r"^(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\s*(?:(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes))?$", txt)
    if hm_words:
        h = float(hm_words.group(1))
        m = float(hm_words.group(2) or 0.0)
        hrs = h + m / 60.0
        return round(hrs, 2) if 0.0 < hrs <= 24.0 else None
    hm_colon = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", txt)
    if hm_colon:
        hrs = float(hm_colon.group(1)) + float(hm_colon.group(2)) / 60.0 + float(hm_colon.group(3) or 0.0) / 3600.0
        return round(hrs, 2) if 0.0 < hrs <= 24.0 else None

    num = _parse_flexible_float(txt)
    if num is None or num <= 0:
        return None
    if "sec" in txt or num > 1440.0:
        hrs = num / 3600.0
    elif "min" in txt or assume_minutes or num > 24.0:
        hrs = num / 60.0
    else:
        hrs = num
    return round(hrs, 2) if 0.0 < hrs <= 24.0 else None


def _parse_weight_kg(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    num = _parse_flexible_float(val)
    if num is None:
        return None
    txt = str(val).strip().lower()
    kg = num * 0.45359237 if ("lb" in txt or "pound" in txt) else num
    return round(kg, 1) if 25.0 <= kg <= 250.0 else None


def _parse_duration_min(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if float(val) > 0 else None
    txt = str(val).strip().lower()
    if txt in _BLANK_STRINGS:
        return None
    hms = re.match(r"^(\d+):(\d{1,2}):(\d{1,2})$", txt)
    if hms:
        return round(int(hms.group(1)) * 60.0 + int(hms.group(2)) + int(hms.group(3)) / 60.0, 2)
    ms = re.match(r"^(\d+):(\d{1,2})$", txt)
    if ms:
        return round(int(ms.group(1)) + int(ms.group(2)) / 60.0, 2)
    hm_words = re.match(r"^(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\s*(?:(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes))?$", txt)
    if hm_words:
        return round(float(hm_words.group(1)) * 60.0 + float(hm_words.group(2) or 0.0), 2)
    num = _parse_flexible_float(txt)
    if num is None or num <= 0:
        return None
    if "sec" in txt:
        return round(num / 60.0, 2)
    if "hr" in txt or "hour" in txt:
        return round(num * 60.0, 2)
    return float(num)


def _parse_distance_km(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    num = _parse_flexible_float(val)
    if num is None or num <= 0:
        return 0.0
    txt = str(val).strip().lower()
    if "mi" in txt:
        return round(num * 1.609344, 3)
    if "km" in txt:
        return round(num, 3)
    if "meter" in txt or "metre" in txt or re.search(r"\bm\b", txt):
        return round(num / 1000.0, 3)
    return round(num, 3)


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in {"1", "true", "yes", "on", "indoor"}


def _parse_iso_date(val: Any) -> str:
    if isinstance(val, str):
        m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", val.strip())
        if m:
            try:
                return date.fromisoformat(m.group(1)).isoformat()
            except ValueError:
                pass
    return date.today().isoformat()


@router.get("/health/checkin")
def get_health_checkin(
    target_date: str | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    d_iso = _parse_iso_date(target_date) if target_date else date.today().isoformat()
    row = db.get(DailyReadiness, d_iso)
    checkin = {**serialize_readiness(row), "date": d_iso}
    recent_rows = (
        db.query(DailyReadiness)
        .order_by(DailyReadiness.date.desc())
        .limit(7)
        .all()
    )
    return {
        "date": d_iso,
        "checkin": checkin,
        "recent_7d": [serialize_readiness(r) for r in recent_rows],
    }


@router.post("/health/checkin")
def post_health_checkin(payload: HealthCheckinRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    d_iso = _parse_iso_date(payload.date) if payload.date else date.today().isoformat()
    now_iso = utc_now_iso()

    row = db.get(DailyReadiness, d_iso)
    if row is None:
        row = DailyReadiness(date=d_iso, source="checkin", updated_at=now_iso)
        db.add(row)

    for field in (
        "hrv_ms",
        "resting_hr",
        "sleep_hours",
        "sleep_score",
        "vo2_max",
        "body_weight_kg",
        "soreness_score",
        "energy_score",
        "notes",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(row, field, val)
    row.updated_at = now_iso

    db.flush()
    recalculate_readiness_series(db, profile)
    breakdown = getattr(row, "_breakdown", [])
    props = evaluate_adaptations(db, profile)
    db.commit()
    db.refresh(row)

    return {"status": "ok", "readiness": serialize_readiness(row, breakdown=breakdown), "new_proposals": len(props)}


@router.post("/shortcuts/health-sync")
def shortcut_health_sync(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    d_iso = _parse_iso_date(payload.get("date") or payload.get("local_date"))
    now_iso = utc_now_iso()

    hrv = _parse_flexible_float(payload.get("hrv_ms") or payload.get("hrv") or payload.get("hrv_sdnn"))
    if hrv is not None and not (5.0 <= hrv <= 300.0):
        hrv = None
    rhr = _parse_flexible_float(payload.get("resting_hr") or payload.get("rhr") or payload.get("resting_heart_rate"))
    if rhr is not None and not (25.0 <= rhr <= 140.0):
        rhr = None

    raw_sleep = payload.get("sleep_hours") if payload.get("sleep_hours") not in (None, "") else (
        payload.get("sleep") if payload.get("sleep") not in (None, "") else payload.get("sleep_minutes")
    )
    assume_sleep_min = payload.get("sleep_hours") in (None, "") and payload.get("sleep") in (None, "") and payload.get("sleep_minutes") not in (None, "")
    sleep_h = _parse_sleep_hours(raw_sleep, assume_minutes=assume_sleep_min)
    sleep_score = _parse_flexible_float(payload.get("sleep_score") or payload.get("sleep_quality_score"))
    if sleep_score is not None and not (0.0 <= sleep_score <= 100.0):
        sleep_score = None

    vo2 = _parse_flexible_float(payload.get("vo2_max") or payload.get("vo2max"))
    if vo2 is not None and not (15.0 <= vo2 <= 95.0):
        vo2 = None

    weight_kg = _parse_weight_kg(
        payload.get("body_weight_kg") or payload.get("weight_kg") or payload.get("weight") or payload.get("body_mass")
    )
    soreness = _parse_flexible_int(
        payload.get("soreness_score") if payload.get("soreness_score") not in (None, "") else payload.get("soreness"),
        0,
        5,
    )
    energy = _parse_flexible_int(
        payload.get("energy_score") if payload.get("energy_score") not in (None, "") else payload.get("energy"),
        1,
        5,
    )
    notes_val = str(payload.get("notes")).strip() if isinstance(payload.get("notes"), str) and payload.get("notes").strip() else None

    row = db.get(DailyReadiness, d_iso)
    if row is None:
        row = DailyReadiness(date=d_iso, source="shortcut", updated_at=now_iso)
        db.add(row)

    updates: dict[str, Any] = {
        "hrv_ms": round(hrv, 1) if hrv is not None else None,
        "resting_hr": round(rhr, 1) if rhr is not None else None,
        "sleep_hours": sleep_h,
        "sleep_score": round(sleep_score, 1) if sleep_score is not None else None,
        "vo2_max": round(vo2, 1) if vo2 is not None else None,
        "body_weight_kg": weight_kg,
        "soreness_score": soreness,
        "energy_score": energy,
        "notes": notes_val,
    }
    updated_fields: list[str] = []
    for k, v in updates.items():
        if v is not None:
            setattr(row, k, v)
            updated_fields.append(k)
    row.updated_at = now_iso
    profile.last_shortcut_sync_at = now_iso

    db.flush()
    recalculate_readiness_series(db, profile)
    breakdown = getattr(row, "_breakdown", [])
    props = evaluate_adaptations(db, profile)
    db.commit()
    db.refresh(row)

    msg = (
        f"Synced {', '.join(updated_fields)} for {d_iso} · Readiness {row.readiness_score:.0f}/100"
        if updated_fields
        else f"Shortcut received for {d_iso} · Readiness {row.readiness_score:.0f}/100"
    )
    return {
        "status": "ok",
        "date": d_iso,
        "updated_fields": updated_fields,
        "readiness": serialize_readiness(row, breakdown=breakdown),
        "message": msg,
        "new_proposals": len(props),
    }


@router.post("/shortcuts/log-workout")
def shortcut_log_workout(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    raw_sport = str(payload.get("sport_type") or payload.get("sport") or payload.get("type") or "running").strip()
    sport_type, is_running = normalize_sport_type(raw_sport)

    raw_dur = payload.get("duration_min") if payload.get("duration_min") not in (None, "") else payload.get("duration")
    dur_min = _parse_duration_min(raw_dur)
    if dur_min is None or dur_min <= 0 or dur_min > 1440.0:
        raise HTTPException(status_code=400, detail="duration_min (or duration) is required and must be between 0 and 1440 minutes")

    raw_dist = payload.get("distance_km") if payload.get("distance_km") not in (None, "") else payload.get("distance")
    dist_km = min(300.0, _parse_distance_km(raw_dist))
    local_date = _parse_iso_date(payload.get("local_date") or payload.get("date"))

    avg_hr = _parse_flexible_float(payload.get("avg_hr") or payload.get("heart_rate") or payload.get("average_hr"))
    if avg_hr is not None and not (40.0 <= avg_hr <= 230.0):
        avg_hr = None
    max_hr = _parse_flexible_float(payload.get("max_hr"))
    if max_hr is not None and not (40.0 <= max_hr <= 235.0):
        max_hr = None

    rpe = _parse_flexible_int(payload.get("rpe"), 1, 10)
    soreness = _parse_flexible_int(
        payload.get("soreness_score") if payload.get("soreness_score") not in (None, "") else payload.get("soreness"),
        0,
        5,
    )
    raw_feel = str(payload.get("feel") or "").strip().lower()
    feel = raw_feel if raw_feel in {"great", "good", "ok", "tired", "sore"} else None
    is_indoor = _parse_bool(payload.get("is_indoor") if payload.get("is_indoor") is not None else payload.get("indoor")) or (
        "treadmill" in raw_sport.lower() or "indoor" in raw_sport.lower()
    )

    name = str(payload.get("name") or "").strip() or (f"Apple Watch {sport_type.title()}")
    notes = str(payload.get("notes") or "").strip() if payload.get("notes") not in (None, "") else ""

    dur_s = max(1, int(round(dur_min * 60.0)))
    dist_m = round(dist_km * 1000.0, 1)
    avg_pace = round(dur_s / dist_km, 1) if (is_running and dist_km > 0.1) else None
    load = compute_activity_load(sport_type, dur_s, avg_hr, profile.max_hr, profile.resting_hr, rpe)
    now_iso = utc_now_iso()

    act = Activity(
        id=new_id("act"),
        external_uid=f"shortcut-{new_id()}",
        source="shortcut",
        sport_type=sport_type,
        is_running=is_running,
        is_indoor=is_indoor,
        name=name,
        start_time=now_iso,
        local_date=local_date,
        duration_s=dur_s,
        distance_m=dist_m,
        avg_pace_sec_km=avg_pace,
        avg_hr=avg_hr,
        max_hr=max_hr,
        training_load=load,
        rpe=rpe,
        feel=feel,
        soreness_score=soreness,
        notes=notes,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(act)
    db.flush()

    wo = match_activity_to_workout(db, act, profile) if is_running else None
    profile.last_shortcut_sync_at = now_iso
    latest_r = recalculate_readiness_series(db, profile)
    props = evaluate_adaptations(db, profile)
    db.commit()

    if is_running and dist_km > 0.1 and avg_pace:
        msg = f"Logged {name} ({dist_km:.2f} km @ {format_pace(avg_pace, profile.unit_system)}) · Readiness {latest_r.readiness_score:.0f}/100"
    else:
        msg = f"Logged {name} ({int(round(dur_min))}m · Load {load:.0f}) · Readiness {latest_r.readiness_score:.0f}/100"
    if wo:
        msg += f" · Matched {wo.title}"
    return {
        "status": "ok",
        "activity_id": act.id,
        "sport_type": sport_type,
        "training_load": load,
        "message": msg,
        "new_proposals": len(props),
    }


@router.post("/shortcuts/sync-now")
async def shortcut_sync_now(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    if not profile.intervals_api_key.strip():
        raise HTTPException(status_code=400, detail="Intervals.icu API key is not configured in Settings")

    try:
        pull_res = await pull_from_intervals(db, profile, lookback_days=14)
        push_res = await push_planned_workouts_to_intervals(db, profile)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Intervals.icu sync failed: {exc}") from exc

    profile.last_shortcut_sync_at = utc_now_iso()
    db.commit()
    created_n = pull_res.get("activities_created", 0)
    matched_n = pull_res.get("workouts_matched", 0)
    pushed_n = push_res.get("pushed", 0)
    msg = f"Pulled {created_n} new ({matched_n} matched) · Pushed {pushed_n} workouts"
    return {"status": "ok", "pull": pull_res, "push": push_res, "message": msg}


@router.get("/settings")
def get_settings_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return serialize_profile(get_profile(db))


@router.put("/settings")
def update_settings_endpoint(payload: ProfileSettingsUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    vdot_changed = False
    sleep_target_changed = False
    for field, val in payload.model_dump(exclude_none=True).items():
        if field == "current_vdot" and abs(float(val) - profile.current_vdot) >= 0.05:
            vdot_changed = True
            profile.vdot_source = "manual"
        if field == "sleep_target_hours" and abs(float(val) - getattr(profile, "sleep_target_hours", 7.5)) >= 0.05:
            sleep_target_changed = True
        setattr(profile, field, val)
    profile.updated_at = utc_now_iso()

    if vdot_changed:
        plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
        if plan:
            repace_future_workouts(db, plan, profile.current_vdot, profile)
    if sleep_target_changed:
        recalculate_readiness_series(db, profile)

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

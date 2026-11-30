"""Intervals.icu REST API client for Watch WorkoutKit sync and activity/wellness pull."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import AthleteProfile, PlannedWorkout, TrainingPlan, utc_now_iso
from .importers import ingest_activities_and_metrics, normalize_sport_type
from .workout_export import workout_to_intervals_dsl

INTERVALS_BASE = "https://intervals.icu/api/v1"


def _auth(api_key: str) -> tuple[str, str]:
    return ("API_KEY", api_key.strip())


async def test_intervals_connection(athlete_id: str, api_key: str) -> dict[str, Any]:
    """Validate Intervals.icu credentials by querying athlete profile."""
    if not api_key.strip():
        return {"ok": False, "error": "API key is empty"}
    aid = (athlete_id or "0").strip() or "0"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{INTERVALS_BASE}/athlete/{aid}", auth=_auth(api_key))
        if resp.status_code != 200:
            return {"ok": False, "status_code": resp.status_code, "error": resp.text[:300]}
        data = resp.json()
        return {
            "ok": True,
            "athlete_id": str(data.get("id") or aid),
            "name": data.get("name") or data.get("firstname") or "Intervals Athlete",
        }


async def push_planned_workouts_to_intervals(
    db: Session,
    profile: AthleteProfile,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Bulk-upsert upcoming running workouts to Intervals.icu using idempotent external_id."""
    if not profile.intervals_api_key.strip():
        return {"pushed": 0, "skipped_deleted": 0, "configured": False}

    aid = (profile.intervals_athlete_id or "0").strip() or "0"
    plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
    if not plan:
        return {"pushed": 0, "skipped_deleted": 0, "configured": True}

    today = date.today()
    horizon = (today + timedelta(days=max(3, profile.intervals_sync_days))).isoformat()
    today_iso = today.isoformat()

    upcoming = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.scheduled_date >= today_iso,
            PlannedWorkout.scheduled_date <= horizon,
            PlannedWorkout.category.in_(["run", "race"]),
        )
        .all()
    )

    to_upsert: list[dict[str, Any]] = []
    upsert_refs: list[PlannedWorkout] = []
    to_delete_ids: list[str] = []
    delete_refs: list[PlannedWorkout] = []

    for wo in upcoming:
        ext_id = f"strideforge-wo-{wo.id}"
        if wo.status == "scheduled":
            to_upsert.append(
                {
                    "category": "WORKOUT",
                    "type": "Run",
                    "name": wo.title,
                    "start_date_local": f"{wo.scheduled_date}T07:30:00",
                    "external_id": ext_id,
                    "description": workout_to_intervals_dsl(wo, profile),
                }
            )
            upsert_refs.append(wo)
        elif wo.status in {"skipped", "missed"} and wo.intervals_event_id:
            to_delete_ids.append(wo.intervals_event_id)
            delete_refs.append(wo)

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=20.0)

    now_iso = utc_now_iso()
    pushed_count = 0
    deleted_count = 0
    try:
        if to_upsert:
            resp = await client.post(
                f"{INTERVALS_BASE}/athlete/{aid}/events/bulk",
                params={"upsert": "true"},
                json=to_upsert,
                auth=_auth(profile.intervals_api_key),
            )
            resp.raise_for_status()
            returned = resp.json()
            if isinstance(returned, list):
                by_ext = {str(ev.get("external_id")): str(ev.get("id")) for ev in returned if isinstance(ev, dict)}
            else:
                by_ext = {}
            for wo in upsert_refs:
                ext_id = f"strideforge-wo-{wo.id}"
                wo.intervals_external_id = ext_id
                if ext_id in by_ext:
                    wo.intervals_event_id = by_ext[ext_id]
                wo.intervals_synced_at = now_iso
                pushed_count += 1

        for ev_id, wo in zip(to_delete_ids, delete_refs):
            del_resp = await client.delete(
                f"{INTERVALS_BASE}/athlete/{aid}/events/{ev_id}",
                auth=_auth(profile.intervals_api_key),
            )
            if del_resp.status_code in {200, 204, 404}:
                wo.intervals_event_id = None
                deleted_count += 1

        profile.last_intervals_sync_at = now_iso
        db.commit()
    finally:
        if owns_client:
            await client.aclose()

    return {"pushed": pushed_count, "skipped_deleted": deleted_count, "configured": True}


async def pull_from_intervals(
    db: Session,
    profile: AthleteProfile,
    lookback_days: int = 30,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Pull recent activities & daily wellness (HRV, RHR, sleep) from Intervals.icu."""
    if not profile.intervals_api_key.strip():
        return {"configured": False, "activities_created": 0}

    aid = (profile.intervals_athlete_id or "0").strip() or "0"
    today = date.today()
    oldest = (today - timedelta(days=lookback_days)).isoformat()
    newest = today.isoformat()

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=20.0)

    try:
        act_resp = await client.get(
            f"{INTERVALS_BASE}/athlete/{aid}/activities",
            params={"oldest": oldest, "newest": newest},
            auth=_auth(profile.intervals_api_key),
        )
        act_resp.raise_for_status()
        raw_acts = act_resp.json() or []

        well_resp = await client.get(
            f"{INTERVALS_BASE}/athlete/{aid}/wellness",
            params={"oldest": oldest, "newest": newest},
            auth=_auth(profile.intervals_api_key),
        )
        raw_well = well_resp.json() if well_resp.status_code == 200 else []
    finally:
        if owns_client:
            await client.aclose()

    activities: list[dict[str, Any]] = []
    for a in raw_acts:
        if not isinstance(a, dict):
            continue
        raw_type = str(a.get("type") or a.get("sport_type") or "Run")
        sport_type, is_running = normalize_sport_type(raw_type)
        start_local = str(a.get("start_date_local") or a.get("start_date") or utc_now_iso())
        local_date = start_local[:10]
        dur_s = int(round(float(a.get("moving_time") or a.get("elapsed_time") or 0)))
        dist_m = float(a.get("distance") or 0.0)
        avg_pace = (dur_s / (dist_m / 1000.0)) if is_running and dist_m > 100 and dur_s > 0 else None

        activities.append(
            {
                "external_uid": f"icu-{a.get('id')}",
                "source": "intervals_icu",
                "sport_type": sport_type,
                "is_running": is_running,
                "is_indoor": bool(a.get("trainer")),
                "name": a.get("name") or raw_type,
                "start_time": start_local,
                "local_date": local_date,
                "duration_s": dur_s,
                "distance_m": round(dist_m, 1),
                "avg_pace_sec_km": round(avg_pace, 1) if avg_pace else None,
                "avg_hr": a.get("average_heartrate"),
                "max_hr": a.get("max_heartrate"),
                "active_kcal": a.get("calories"),
                "elevation_gain_m": a.get("total_elevation_gain"),
                "avg_cadence": a.get("average_cadence"),
                "rpe": a.get("icu_rpe") or a.get("perceived_exertion"),
                "splits": [],
                "hr_series": [],
            }
        )

    daily_metrics: list[dict[str, Any]] = []
    for w in raw_well or []:
        if not isinstance(w, dict) or not w.get("id"):
            continue
        sleep_s = w.get("sleepSecs")
        daily_metrics.append(
            {
                "date": str(w["id"])[:10],
                "source": "intervals_icu",
                "hrv_ms": w.get("hrv") or w.get("hrvSDNN"),
                "resting_hr": w.get("restingHR"),
                "sleep_hours": round(float(sleep_s) / 3600.0, 2) if sleep_s else None,
                "vo2_max": w.get("vo2max"),
                "body_weight_kg": w.get("weight"),
            }
        )

    res = ingest_activities_and_metrics(db, activities, daily_metrics, profile)
    profile.last_intervals_sync_at = utc_now_iso()
    db.commit()
    return {"configured": True, **res}

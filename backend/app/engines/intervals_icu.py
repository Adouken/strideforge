"""Intervals.icu REST API client for Watch WorkoutKit sync and activity/wellness pull."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import Activity, AthleteProfile, PlannedWorkout, TrainingPlan, utc_now_iso
from .importers import _downsample_series, ingest_activities_and_metrics, normalize_sport_type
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
        return {"pushed": 0, "skipped_deleted": 0, "stale_deleted": 0, "configured": True}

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
    stale_deleted_count = 0
    active_ext_ids = {f"strideforge-wo-{wo.id}" for wo in upsert_refs}
    explicit_delete_ids = {str(x) for x in to_delete_ids}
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

        # Remove orphaned StrideForge workouts from archived/reconfigured plans
        try:
            ev_resp = await client.get(
                f"{INTERVALS_BASE}/athlete/{aid}/events",
                params={"oldest": today_iso, "newest": horizon, "category": "WORKOUT"},
                auth=_auth(profile.intervals_api_key),
            )
            if ev_resp.status_code == 200:
                for ev in ev_resp.json() or []:
                    if not isinstance(ev, dict):
                        continue
                    ext = str(ev.get("external_id") or "")
                    ev_id = ev.get("id")
                    if (
                        ext.startswith("strideforge-wo-")
                        and ext not in active_ext_ids
                        and ev_id is not None
                        and str(ev_id) not in explicit_delete_ids
                    ):
                        s_del = await client.delete(
                            f"{INTERVALS_BASE}/athlete/{aid}/events/{ev_id}",
                            auth=_auth(profile.intervals_api_key),
                        )
                        if s_del.status_code in {200, 204, 404}:
                            stale_deleted_count += 1
        except httpx.HTTPError:
            pass

        profile.last_intervals_sync_at = now_iso
        db.commit()
    finally:
        if owns_client:
            await client.aclose()

    return {
        "pushed": pushed_count,
        "skipped_deleted": deleted_count,
        "stale_deleted": stale_deleted_count,
        "configured": True,
    }


def _parse_intervals_splits(raw_intervals: Any) -> list[dict[str, Any]]:
    """Parse Intervals.icu /intervals or icu_intervals array into normalized workout splits."""
    if isinstance(raw_intervals, dict):
        items = raw_intervals.get("icu_intervals") or raw_intervals.get("intervals") or []
    elif isinstance(raw_intervals, list):
        items = raw_intervals
    else:
        return []

    splits: list[dict[str, Any]] = []
    work_n = 0
    rec_n = 0
    for iv in items:
        if not isinstance(iv, dict):
            continue
        dist = float(iv.get("distance") or 0.0)
        dur = float(iv.get("moving_time") or iv.get("elapsed_time") or 0.0)
        if dist < 50.0 or dur <= 0.0:
            continue

        iv_type = str(iv.get("type") or "").strip().upper()
        if iv_type == "WORK":
            work_n += 1
        elif iv_type == "RECOVERY":
            rec_n += 1

        raw_label = str(iv.get("label") or "").strip()
        if raw_label:
            label = raw_label
        elif iv_type == "WORK":
            label = f"Work {work_n}"
        elif iv_type == "RECOVERY":
            label = f"Rec {rec_n}"
        else:
            label = f"Split {len(splits) + 1}"

        avg_hr_val = iv.get("average_heartrate") or iv.get("avg_hr")
        splits.append(
            {
                "split": len(splits) + 1,
                "label": label,
                "type": iv_type,
                "distance_m": round(dist, 1),
                "duration_s": round(dur, 1),
                "pace_sec_km": round(dur / (dist / 1000.0), 1),
                "avg_hr": round(float(avg_hr_val), 1) if avg_hr_val else None,
            }
        )
    return splits


def _parse_intervals_hr_stream(raw_streams: Any) -> list[float]:
    """Parse Intervals.icu /streams.json heartrate response into downsampled bpm series."""
    raw_points: list[Any] = []
    if isinstance(raw_streams, list):
        for s in raw_streams:
            if isinstance(s, dict) and str(s.get("type") or "").lower() in {"heartrate", "heart_rate"}:
                data = s.get("data")
                if isinstance(data, list):
                    raw_points = data
                    break
    elif isinstance(raw_streams, dict):
        hr_obj = raw_streams.get("heartrate") or raw_streams.get("heart_rate")
        if isinstance(hr_obj, list):
            raw_points = hr_obj
        elif isinstance(hr_obj, dict) and isinstance(hr_obj.get("data"), list):
            raw_points = hr_obj["data"]

    vals: list[float] = []
    for v in raw_points:
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if 30.0 <= fv <= 240.0:
            vals.append(fv)
    return _downsample_series(vals, max_points=120) if vals else []


async def pull_from_intervals(
    db: Session,
    profile: AthleteProfile,
    lookback_days: int = 30,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Pull recent activities (with splits & HR stream) and daily wellness from Intervals.icu."""
    if not profile.intervals_api_key.strip():
        return {"configured": False, "activities_created": 0}

    aid = (profile.intervals_athlete_id or "0").strip() or "0"
    today = date.today()
    oldest = (today - timedelta(days=lookback_days)).isoformat()
    newest = today.isoformat()

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=20.0)

    activities: list[dict[str, Any]] = []
    raw_well: list[Any] = []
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

        detail_fetches = 0
        for a in raw_acts:
            if not isinstance(a, dict):
                continue
            dur_s = int(round(float(a.get("moving_time") or a.get("elapsed_time") or 0)))
            dist_m = float(a.get("distance") or 0.0)
            if dur_s <= 0 and dist_m <= 0:
                continue

            raw_type = str(a.get("type") or a.get("sport_type") or "Run")
            sport_type, is_running = normalize_sport_type(raw_type)
            start_local = str(a.get("start_date_local") or a.get("start_date") or utc_now_iso())
            local_date = start_local[:10]
            avg_pace = (dur_s / (dist_m / 1000.0)) if is_running and dist_m > 100 and dur_s > 0 else None

            raw_id = a.get("id")
            splits = _parse_intervals_splits(a.get("icu_intervals"))
            existing = (
                db.query(Activity).filter(Activity.external_uid == f"icu-{raw_id}").first()
                if raw_id is not None
                else None
            )
            needs_splits = is_running and not splits and (existing is None or existing.splits_json in {"", "[]"})
            needs_hr = existing is None or existing.hr_series_json in {"", "[]"}
            hr_series: list[float] = []

            if raw_id is not None and (needs_splits or needs_hr) and detail_fetches < 15:
                detail_fetches += 1
                if needs_splits:
                    try:
                        iv_resp = await client.get(
                            f"{INTERVALS_BASE}/activity/{raw_id}/intervals",
                            auth=_auth(profile.intervals_api_key),
                        )
                        if iv_resp.status_code == 200:
                            splits = _parse_intervals_splits(iv_resp.json())
                    except httpx.HTTPError:
                        pass
                if needs_hr:
                    try:
                        st_resp = await client.get(
                            f"{INTERVALS_BASE}/activity/{raw_id}/streams.json",
                            params={"types": "heartrate"},
                            auth=_auth(profile.intervals_api_key),
                        )
                        if st_resp.status_code == 200:
                            hr_series = _parse_intervals_hr_stream(st_resp.json())
                    except httpx.HTTPError:
                        pass

            activities.append(
                {
                    "external_uid": f"icu-{raw_id}",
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
                    "splits": splits,
                    "hr_series": hr_series,
                }
            )
    finally:
        if owns_client:
            await client.aclose()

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

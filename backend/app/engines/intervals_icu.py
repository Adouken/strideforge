"""Intervals.icu REST API client for Watch WorkoutKit sync and activity/wellness pull."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import Activity, AthleteProfile, PlannedWorkout, TrainingPlan, utc_now_iso
from .adaptation import _best_work_pace_from_splits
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


def _extract_streams_map(raw_streams: Any) -> dict[str, list[Any]]:
    """Normalize Intervals.icu /streams.json (list or dict shape) into `{stream_type: data}`."""
    aliases = {"heart_rate": "heartrate", "fixed_altitude": "altitude", "run_cadence": "cadence"}
    out: dict[str, list[Any]] = {}
    if isinstance(raw_streams, list):
        for s in raw_streams:
            if not isinstance(s, dict):
                continue
            raw_t = str(s.get("type") or "").strip().lower()
            key = aliases.get(raw_t, raw_t)
            data = s.get("data")
            if key and isinstance(data, list):
                out[key] = data
    elif isinstance(raw_streams, dict):
        for k, v in raw_streams.items():
            raw_t = str(k or "").strip().lower()
            key = aliases.get(raw_t, raw_t)
            if isinstance(v, list):
                out[key] = v
            elif isinstance(v, dict) and isinstance(v.get("data"), list):
                out[key] = v["data"]
    return out


def _parse_intervals_hr_stream(raw_streams: Any) -> list[float]:
    """Parse Intervals.icu /streams.json heartrate response into downsampled bpm series."""
    streams_map = _extract_streams_map(raw_streams)
    raw_points = streams_map.get("heartrate") or []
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


def _compute_km_splits_from_streams(streams_map: dict[str, list[Any]]) -> list[dict[str, Any]]:
    """Compute exact per-kilometre pace, avg/max HR, elevation gain/loss, and cadence splits."""
    dist_arr = streams_map.get("distance") or []
    if len(dist_arr) < 2:
        return []
    time_arr = streams_map.get("time") or []
    hr_arr = streams_map.get("heartrate") or []
    alt_arr = streams_map.get("altitude") or []
    cad_arr = streams_map.get("cadence") or []

    def _f(arr: list[Any], idx: int) -> float | None:
        if idx >= len(arr) or arr[idx] is None:
            return None
        try:
            return float(arr[idx])
        except (TypeError, ValueError):
            return None

    first_d = _f(dist_arr, 0)
    last_d = _f(dist_arr, len(dist_arr) - 1)
    if first_d is None or last_d is None or (last_d - first_d) < 500.0:
        return []

    splits: list[dict[str, Any]] = []
    split_num = 1
    split_start_d = first_d
    next_target_m = first_d + 1000.0
    split_moving_s = 0.0
    split_hrs: list[float] = []
    split_cads: list[float] = []
    split_gain = 0.0
    split_loss = 0.0

    hr0 = _f(hr_arr, 0)
    if hr0 is not None and 30.0 <= hr0 <= 240.0:
        split_hrs.append(hr0)
    cad0 = _f(cad_arr, 0)
    if cad0 is not None and cad0 > 0:
        split_cads.append(cad0 * 2.0 if 50.0 <= cad0 <= 115.0 else cad0)

    def _flush_split(dist_covered: float, moving_s: float, label: str) -> None:
        if dist_covered < 1.0 or moving_s <= 0.0:
            return
        pace_s = round(moving_s / (dist_covered / 1000.0), 1)
        splits.append(
            {
                "split": len(splits) + 1,
                "label": label,
                "kind": "km",
                "distance_m": round(dist_covered, 1),
                "duration_s": round(moving_s, 1),
                "pace_sec_km": pace_s,
                "avg_hr": round(sum(split_hrs) / len(split_hrs), 1) if split_hrs else None,
                "max_hr": round(max(split_hrs), 1) if split_hrs else None,
                "elev_gain_m": round(split_gain, 1) if split_gain > 0 else 0.0,
                "elev_loss_m": round(split_loss, 1) if split_loss > 0 else 0.0,
                "avg_cadence": round(sum(split_cads) / len(split_cads), 1) if split_cads else None,
            }
        )

    prev_d = first_d
    prev_t = _f(time_arr, 0) if time_arr else 0.0
    if prev_t is None:
        prev_t = 0.0
    prev_alt = _f(alt_arr, 0)

    for i in range(1, len(dist_arr)):
        cur_d_raw = _f(dist_arr, i)
        cur_d = prev_d if cur_d_raw is None else max(prev_d, cur_d_raw)
        cur_t_raw = _f(time_arr, i) if time_arr else float(i)
        cur_t = (prev_t + 1.0) if cur_t_raw is None else max(prev_t, cur_t_raw)
        cur_hr = _f(hr_arr, i)
        cur_alt = _f(alt_arr, i)
        cur_cad = _f(cad_arr, i)

        dd = cur_d - prev_d
        dt = cur_t - prev_t
        seg_moving_dt = 0.0 if (dt > 10.0 and dd < 2.0) else max(0.0, dt)

        step_gain = 0.0
        step_loss = 0.0
        if cur_alt is not None and prev_alt is not None:
            alt_diff = cur_alt - prev_alt
            if abs(alt_diff) <= 15.0:
                if alt_diff > 0:
                    step_gain = alt_diff
                elif alt_diff < 0:
                    step_loss = abs(alt_diff)

        seg_d_cursor = prev_d
        seg_dt_remaining = seg_moving_dt
        seg_gain_remaining = step_gain
        seg_loss_remaining = step_loss

        while dd > 0.0 and cur_d >= next_target_m:
            rem_to_target = next_target_m - seg_d_cursor
            frac = max(0.0, min(1.0, rem_to_target / max(1e-9, (cur_d - seg_d_cursor))))
            dt_to_cross = seg_dt_remaining * frac
            gain_to_cross = seg_gain_remaining * frac
            loss_to_cross = seg_loss_remaining * frac

            split_moving_s += dt_to_cross
            split_gain += gain_to_cross
            split_loss += loss_to_cross
            if seg_moving_dt > 0.0:
                if cur_hr is not None and 30.0 <= cur_hr <= 240.0:
                    split_hrs.append(cur_hr)
                if cur_cad is not None and cur_cad > 0:
                    split_cads.append(cur_cad * 2.0 if 50.0 <= cur_cad <= 115.0 else cur_cad)

            _flush_split(next_target_m - split_start_d, split_moving_s, f"Km {split_num}")
            split_num += 1
            split_start_d = next_target_m
            next_target_m += 1000.0
            split_moving_s = 0.0
            split_gain = 0.0
            split_loss = 0.0
            split_hrs = []
            split_cads = []

            seg_d_cursor = split_start_d
            seg_dt_remaining -= dt_to_cross
            seg_gain_remaining -= gain_to_cross
            seg_loss_remaining -= loss_to_cross

        split_moving_s += seg_dt_remaining
        split_gain += seg_gain_remaining
        split_loss += seg_loss_remaining
        if seg_moving_dt > 0.0 and cur_d > split_start_d + 1e-6:
            if cur_hr is not None and 30.0 <= cur_hr <= 240.0:
                split_hrs.append(cur_hr)
            if cur_cad is not None and cur_cad > 0:
                split_cads.append(cur_cad * 2.0 if 50.0 <= cur_cad <= 115.0 else cur_cad)

        prev_d = cur_d
        prev_t = cur_t
        if cur_alt is not None:
            prev_alt = cur_alt

    rem_m = prev_d - split_start_d
    if rem_m >= 80.0 and split_moving_s >= 10.0:
        _flush_split(rem_m, split_moving_s, f"Km {split_num} ({rem_m / 1000.0:.2f}k)")

    return splits


def _has_km_splits(splits_json_str: str | None) -> bool:
    import json

    try:
        items = json.loads(splits_json_str or "[]")
    except json.JSONDecodeError:
        return False
    return isinstance(items, list) and any(isinstance(x, dict) and x.get("kind") == "km" for x in items)


async def _fetch_activity_telemetry(
    client: httpx.AsyncClient,
    raw_id: Any,
    api_key: str,
    is_running: bool,
    inline_intervals: Any = None,
    raise_on_error: bool = False,
) -> dict[str, Any]:
    """Fetch streams (per-km splits + HR curve) and structured intervals for an Intervals.icu activity."""
    laps = _parse_intervals_splits(inline_intervals)
    km_splits: list[dict[str, Any]] = []
    hr_series: list[float] = []

    try:
        st_resp = await client.get(
            f"{INTERVALS_BASE}/activity/{raw_id}/streams.json",
            params={"types": "time,distance,heartrate,altitude,cadence"},
            auth=_auth(api_key),
        )
        if st_resp.status_code == 200:
            raw_streams = st_resp.json()
            streams_map = _extract_streams_map(raw_streams)
            hr_series = _parse_intervals_hr_stream(raw_streams)
            if is_running:
                km_splits = _compute_km_splits_from_streams(streams_map)
        elif raise_on_error and st_resp.status_code != 404:
            st_resp.raise_for_status()
    except httpx.HTTPError:
        if raise_on_error:
            raise

    if is_running and not laps:
        try:
            iv_resp = await client.get(
                f"{INTERVALS_BASE}/activity/{raw_id}/intervals",
                auth=_auth(api_key),
            )
            if iv_resp.status_code == 200:
                laps = _parse_intervals_splits(iv_resp.json())
        except httpx.HTTPError:
            pass

    return {
        "splits": km_splits if km_splits else laps,
        "laps": laps,
        "hr_series": hr_series,
    }


async def pull_from_intervals(
    db: Session,
    profile: AthleteProfile,
    lookback_days: int = 30,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Pull recent activities (per-km splits, laps, HR stream) and daily wellness from Intervals.icu."""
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
            inline_laps = _parse_intervals_splits(a.get("icu_intervals"))
            existing = (
                db.query(Activity).filter(Activity.external_uid == f"icu-{raw_id}").first()
                if raw_id is not None
                else None
            )
            needs_splits = is_running and (existing is None or not _has_km_splits(existing.splits_json))
            needs_hr = existing is None or existing.hr_series_json in {"", "[]"}

            splits: list[dict[str, Any]] = list(inline_laps)
            laps: list[dict[str, Any]] = list(inline_laps)
            hr_series: list[float] = []

            if raw_id is not None and (needs_splits or needs_hr) and detail_fetches < 15:
                detail_fetches += 1
                telem = await _fetch_activity_telemetry(
                    client,
                    raw_id,
                    profile.intervals_api_key,
                    is_running,
                    inline_intervals=a.get("icu_intervals"),
                    raise_on_error=False,
                )
                if telem["splits"]:
                    splits = telem["splits"]
                if telem["laps"]:
                    laps = telem["laps"]
                if telem["hr_series"]:
                    hr_series = telem["hr_series"]

            raw_cad = a.get("average_cadence")
            norm_cad = round(float(raw_cad) * 2.0, 1) if raw_cad and 50.0 <= float(raw_cad) <= 115.0 else raw_cad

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
                    "avg_cadence": norm_cad,
                    "rpe": a.get("icu_rpe") or a.get("perceived_exertion"),
                    "splits": splits,
                    "laps": laps,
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
        raw_ss = w.get("sleepScore")
        sleep_score = None
        if raw_ss is not None:
            try:
                ss_f = float(raw_ss)
                if 0.0 <= ss_f <= 100.0:
                    sleep_score = round(ss_f, 1)
            except (TypeError, ValueError):
                pass
        daily_metrics.append(
            {
                "date": str(w["id"])[:10],
                "source": "intervals_icu",
                "hrv_ms": w.get("hrv") or w.get("hrvSDNN"),
                "resting_hr": w.get("restingHR"),
                "sleep_hours": round(float(sleep_s) / 3600.0, 2) if sleep_s else None,
                "sleep_score": sleep_score,
                "vo2_max": w.get("vo2max"),
                "body_weight_kg": w.get("weight"),
            }
        )

    res = ingest_activities_and_metrics(db, activities, daily_metrics, profile)
    profile.last_intervals_sync_at = utc_now_iso()
    db.commit()
    return {"configured": True, **res}


async def refresh_activity_from_intervals(
    db: Session,
    act: Activity,
    profile: AthleteProfile,
    client: httpx.AsyncClient | None = None,
) -> Activity:
    """Force-refresh splits, laps, HR stream, and missing summary metrics for a single Intervals.icu activity."""
    import json

    if not act.external_uid.startswith("icu-"):
        raise ValueError("Activity is not synced from Intervals.icu")
    if not profile.intervals_api_key.strip():
        raise ValueError("Intervals.icu API key is not configured")

    raw_id = act.external_uid[4:]
    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=20.0)

    try:
        telem = await _fetch_activity_telemetry(
            client,
            raw_id,
            profile.intervals_api_key,
            act.is_running,
            raise_on_error=True,
        )
        try:
            act_resp = await client.get(
                f"{INTERVALS_BASE}/activity/{raw_id}",
                auth=_auth(profile.intervals_api_key),
            )
            if act_resp.status_code == 200:
                meta = act_resp.json()
                if isinstance(meta, dict):
                    if meta.get("average_heartrate") and not act.avg_hr:
                        act.avg_hr = meta["average_heartrate"]
                    if meta.get("max_heartrate") and not act.max_hr:
                        act.max_hr = meta["max_heartrate"]
                    if meta.get("total_elevation_gain") is not None and not act.elevation_gain_m:
                        act.elevation_gain_m = meta["total_elevation_gain"]
                    if meta.get("calories") is not None and not act.active_kcal:
                        act.active_kcal = meta["calories"]
                    raw_cad = meta.get("average_cadence")
                    if raw_cad and not act.avg_cadence:
                        act.avg_cadence = round(float(raw_cad) * 2.0, 1) if 50.0 <= float(raw_cad) <= 115.0 else raw_cad
        except httpx.HTTPError:
            pass
    finally:
        if owns_client:
            await client.aclose()

    if telem["splits"]:
        act.splits_json = json.dumps(telem["splits"])
    if telem["laps"]:
        act.laps_json = json.dumps(telem["laps"])
    if telem["hr_series"]:
        act.hr_series_json = json.dumps(telem["hr_series"])

    if act.matched_workout_id:
        wo = db.get(PlannedWorkout, act.matched_workout_id)
        if wo and wo.target_pace_sec_km:
            eval_pace = _best_work_pace_from_splits(act, wo)
            if eval_pace:
                act.pace_delta_pct = round(((eval_pace - wo.target_pace_sec_km) / wo.target_pace_sec_km) * 100.0, 2)

    act.updated_at = utc_now_iso()
    db.commit()
    db.refresh(act)
    return act

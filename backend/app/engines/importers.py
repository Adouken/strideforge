"""Unified ingestion for Health Auto Export webhooks, Apple Health XML/ZIP, GPX & FIT files."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import math
import struct
from typing import Any, IO
import xml.etree.ElementTree as ET
import zipfile

from sqlalchemy.orm import Session

from ..models import Activity, AthleteProfile, DailyReadiness, PlannedWorkout, new_id, utc_now_iso
from .adaptation import _best_work_pace_from_splits, evaluate_adaptations, match_activity_to_workout
from .readiness import compute_activity_load, recalculate_readiness_series

_RUNNING_KEYWORDS = ("run", "running", "treadmill", "trail", "track", "jog")
_SPORT_MAP = {
    "padel": "padel",
    "tennis": "tennis",
    "squash": "squash",
    "racquetball": "tennis",
    "pickleball": "padel",
    "cycling": "cycling",
    "indoor cycling": "cycling",
    "biking": "cycling",
    "strength": "strength",
    "functional strength": "strength",
    "traditional strength": "strength",
    "core": "strength",
    "hiit": "hiit",
    "high intensity": "hiit",
    "swim": "swimming",
    "swimming": "swimming",
    "rowing": "rowing",
    "walk": "walking",
    "walking": "walking",
    "hike": "hiking",
    "hiking": "hiking",
    "yoga": "mobility",
    "flexibility": "mobility",
    "cooldown": "mobility",
}


def normalize_sport_type(raw_name: str | None) -> tuple[str, bool]:
    """Normalize Apple Health / HAE / Intervals workout name into (canonical_sport, is_running)."""
    txt = (raw_name or "").strip().lower()
    if any(k in txt for k in _RUNNING_KEYWORDS):
        return "running", True
    for needle, canonical in _SPORT_MAP.items():
        if needle in txt:
            return canonical, False
    return ("running", True) if not txt else ("other", False)


def _parse_iso_dt(raw: str | None) -> tuple[str, str]:
    """Return (iso_timestamp, local_date YYYY-MM-DD)."""
    if not raw:
        now = datetime.now(timezone.utc)
        return now.replace(microsecond=0).isoformat(), now.date().isoformat()
    cleaned = raw.strip().replace(" +", "+").replace(" -", "-")
    # Handle Apple Health "2026-11-29 08:15:00 +0000" or ISO strings
    for fmt in (
        "%Y-%m-%d %H:%M:%S %z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.replace(microsecond=0).isoformat(), dt.date().isoformat()
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt.replace(microsecond=0).isoformat(), dt.date().isoformat()
    except ValueError:
        return cleaned, cleaned[:10]


def _extract_qty(obj: Any, default_unit: str = "") -> tuple[float | None, str]:
    if obj is None:
        return None, default_unit
    if isinstance(obj, (int, float)):
        return float(obj), default_unit
    if isinstance(obj, dict):
        qty = obj.get("qty") if obj.get("qty") is not None else obj.get("value")
        unit = str(obj.get("units") or obj.get("unit") or default_unit).lower()
        return (float(qty) if qty is not None else None), unit
    return None, default_unit


def _distance_to_meters(obj: Any) -> float:
    qty, unit = _extract_qty(obj, "km")
    if qty is None or qty <= 0:
        return 0.0
    if "mi" in unit:
        return qty * 1609.344
    if unit in {"m", "meter", "meters", "metre", "metres"}:
        return qty
    return qty * 1000.0


def _energy_to_kcal(obj: Any) -> float | None:
    qty, unit = _extract_qty(obj, "kcal")
    if qty is None:
        return None
    if "kj" in unit:
        return round(qty / 4.184, 1)
    return round(qty, 1)


def _downsample_series(values: list[float], max_points: int = 120) -> list[float]:
    if len(values) <= max_points:
        return [round(v, 1) for v in values]
    step = len(values) / float(max_points)
    return [round(values[min(len(values) - 1, int(i * step))], 1) for i in range(max_points)]


def parse_health_auto_export(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse Health Auto Export v2 JSON payload into normalized activities and daily metrics."""
    root = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    raw_workouts = root.get("workouts") or []
    raw_metrics = root.get("metrics") or []

    activities: list[dict[str, Any]] = []
    for w in raw_workouts:
        if not isinstance(w, dict):
            continue
        raw_name = str(w.get("name") or w.get("workoutActivityType") or "Workout")
        sport_type, is_running = normalize_sport_type(raw_name)
        start_iso, local_date = _parse_iso_dt(w.get("start") or w.get("startDate"))

        duration_s = int(round(float(w.get("duration") or 0)))
        if duration_s <= 0 and w.get("end"):
            end_iso, _ = _parse_iso_dt(w.get("end"))
            try:
                duration_s = max(
                    0,
                    int((datetime.fromisoformat(end_iso) - datetime.fromisoformat(start_iso)).total_seconds()),
                )
            except ValueError:
                duration_s = 0

        dist_m = _distance_to_meters(w.get("distance"))
        active_kcal = _energy_to_kcal(w.get("activeEnergyBurned") or w.get("activeEnergy"))

        # Heart rate summary or heartRateData points
        hr_points: list[float] = []
        raw_hr_data = w.get("heartRateData") or w.get("heartRate") or []
        if isinstance(raw_hr_data, list):
            for pt in raw_hr_data:
                if isinstance(pt, dict):
                    val = pt.get("Avg") or pt.get("qty") or pt.get("value")
                    if val is not None:
                        hr_points.append(float(val))
                elif isinstance(pt, (int, float)):
                    hr_points.append(float(pt))

        avg_hr, _ = _extract_qty(w.get("avgHeartRate"))
        max_hr, _ = _extract_qty(w.get("maxHeartRate"))
        if avg_hr is None and hr_points:
            avg_hr = round(sum(hr_points) / len(hr_points), 1)
        if max_hr is None and hr_points:
            max_hr = round(max(hr_points), 1)

        elev_m, _ = _extract_qty(w.get("elevationUp") or w.get("elevationGain"), "m")
        cadence, _ = _extract_qty(w.get("stepCadence") or w.get("cadence"))

        splits: list[dict[str, Any]] = []
        for idx, sp in enumerate(w.get("splits") or w.get("laps") or []):
            if isinstance(sp, dict):
                sp_dist = _distance_to_meters(sp.get("distance") or 1000)
                sp_dur = float(sp.get("duration") or 0)
                pace = (sp_dur / (sp_dist / 1000.0)) if sp_dist > 0 and sp_dur > 0 else None
                splits.append({"split": idx + 1, "distance_m": round(sp_dist, 1), "duration_s": round(sp_dur, 1), "pace_sec_km": round(pace, 1) if pace else None})

        uid = str(w.get("id") or f"hae-{sport_type}-{start_iso}-{int(round(dist_m))}-{duration_s}")
        avg_pace = (duration_s / (dist_m / 1000.0)) if is_running and dist_m > 100 and duration_s > 0 else None

        activities.append(
            {
                "external_uid": uid,
                "source": "health_auto_export",
                "sport_type": sport_type,
                "is_running": is_running,
                "is_indoor": bool(w.get("isIndoor")) or "indoor" in raw_name.lower() or "treadmill" in raw_name.lower(),
                "name": raw_name,
                "start_time": start_iso,
                "local_date": local_date,
                "duration_s": duration_s,
                "distance_m": round(dist_m, 1),
                "avg_pace_sec_km": round(avg_pace, 1) if avg_pace else None,
                "avg_hr": avg_hr,
                "max_hr": max_hr,
                "active_kcal": active_kcal,
                "elevation_gain_m": elev_m,
                "avg_cadence": cadence,
                "splits": splits,
                "hr_series": _downsample_series(hr_points),
            }
        )

    daily_by_date: dict[str, dict[str, Any]] = {}
    for m in raw_metrics:
        if not isinstance(m, dict):
            continue
        m_name = str(m.get("name") or "").lower()
        for sample in m.get("data") or []:
            if not isinstance(sample, dict):
                continue
            _, d_iso = _parse_iso_dt(sample.get("date"))
            bucket = daily_by_date.setdefault(d_iso, {"date": d_iso, "source": "health_auto_export"})
            qty = sample.get("qty") if sample.get("qty") is not None else sample.get("Avg")
            if "heart_rate_variability" in m_name or "hrv" in m_name:
                if qty is not None:
                    bucket["hrv_ms"] = round(float(qty), 1)
            elif "resting_heart_rate" in m_name:
                if qty is not None:
                    bucket["resting_hr"] = round(float(qty), 1)
            elif "sleep" in m_name:
                asleep = sample.get("asleep") or sample.get("totalSleep") or qty
                if asleep is not None:
                    val = float(asleep)
                    # Sleep may arrive in minutes or hours
                    bucket["sleep_hours"] = round(val / 60.0 if val > 24.0 else val, 2)
            elif "vo2" in m_name:
                if qty is not None:
                    bucket["vo2_max"] = round(float(qty), 1)
            elif "weight" in m_name or "body_mass" in m_name:
                if qty is not None:
                    units = str(m.get("units") or "").lower()
                    w_val = float(qty)
                    bucket["body_weight_kg"] = round(w_val * 0.453592 if "lb" in units else w_val, 1)

    return activities, list(daily_by_date.values())


def parse_apple_health_xml_stream(
    file_obj: IO[bytes],
    lookback_days: int = 365,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Memory-bounded streaming iterparse over Apple Health export.xml."""
    cutoff_date = (date.today() - timedelta(days=lookback_days)).isoformat()
    activities: list[dict[str, Any]] = []
    daily_accum: dict[str, dict[str, list[float]]] = {}

    context = ET.iterparse(file_obj, events=("end",))
    for _event, elem in context:
        tag = elem.tag
        if tag == "Workout":
            start_raw = elem.attrib.get("startDate")
            start_iso, local_date = _parse_iso_dt(start_raw)
            if local_date >= cutoff_date:
                raw_type = elem.attrib.get("workoutActivityType", "")
                clean_name = raw_type.replace("HKWorkoutActivityType", "").replace("_", " ").strip() or "Workout"
                sport_type, is_running = normalize_sport_type(clean_name)
                dur_min = float(elem.attrib.get("duration") or 0)
                dur_unit = elem.attrib.get("durationUnit", "min").lower()
                duration_s = int(round(dur_min * (1.0 if "s" in dur_unit and "m" not in dur_unit else 60.0)))

                dist_raw = elem.attrib.get("totalDistance")
                dist_unit = (elem.attrib.get("totalDistanceUnit") or "km").lower()
                dist_m = 0.0
                if dist_raw:
                    dv = float(dist_raw)
                    dist_m = dv * 1609.344 if "mi" in dist_unit else (dv if dist_unit == "m" else dv * 1000.0)

                kcal = float(elem.attrib["totalEnergyBurned"]) if elem.attrib.get("totalEnergyBurned") else None
                avg_hr = None
                max_hr = None
                for stat in elem.findall("WorkoutStatistics"):
                    stype = stat.attrib.get("type", "")
                    if "HeartRate" in stype:
                        if stat.attrib.get("average"):
                            avg_hr = round(float(stat.attrib["average"]), 1)
                        if stat.attrib.get("maximum"):
                            max_hr = round(float(stat.attrib["maximum"]), 1)
                    elif "DistanceWalkingRunning" in stype and dist_m <= 0 and stat.attrib.get("sum"):
                        s_val = float(stat.attrib["sum"])
                        s_unit = (stat.attrib.get("unit") or "km").lower()
                        dist_m = s_val * 1609.344 if "mi" in s_unit else (s_val if s_unit == "m" else s_val * 1000.0)

                avg_pace = (duration_s / (dist_m / 1000.0)) if is_running and dist_m > 100 and duration_s > 0 else None
                uid = f"ahxml-{sport_type}-{start_iso}-{int(round(dist_m))}-{duration_s}"
                activities.append(
                    {
                        "external_uid": uid,
                        "source": "apple_health_xml",
                        "sport_type": sport_type,
                        "is_running": is_running,
                        "is_indoor": "indoor" in clean_name.lower(),
                        "name": clean_name,
                        "start_time": start_iso,
                        "local_date": local_date,
                        "duration_s": duration_s,
                        "distance_m": round(dist_m, 1),
                        "avg_pace_sec_km": round(avg_pace, 1) if avg_pace else None,
                        "avg_hr": avg_hr,
                        "max_hr": max_hr,
                        "active_kcal": round(kcal, 1) if kcal else None,
                        "elevation_gain_m": None,
                        "avg_cadence": None,
                        "splits": [],
                        "hr_series": [],
                    }
                )
            elem.clear()

        elif tag == "Record":
            rtype = elem.attrib.get("type", "")
            if rtype in {
                "HKQuantityTypeIdentifierHeartRateVariabilitySDNN",
                "HKQuantityTypeIdentifierRestingHeartRate",
                "HKQuantityTypeIdentifierVO2Max",
                "HKQuantityTypeIdentifierBodyMass",
            }:
                _, local_date = _parse_iso_dt(elem.attrib.get("startDate"))
                if local_date >= cutoff_date and elem.attrib.get("value"):
                    val = float(elem.attrib["value"])
                    bucket = daily_accum.setdefault(local_date, {})
                    if "Variability" in rtype:
                        bucket.setdefault("hrv_ms", []).append(val)
                    elif "RestingHeartRate" in rtype:
                        bucket.setdefault("resting_hr", []).append(val)
                    elif "VO2Max" in rtype:
                        bucket.setdefault("vo2_max", []).append(val)
                    elif "BodyMass" in rtype:
                        unit = (elem.attrib.get("unit") or "kg").lower()
                        bucket.setdefault("body_weight_kg", []).append(val * 0.453592 if "lb" in unit else val)
            elem.clear()

    daily_metrics: list[dict[str, Any]] = []
    for d_iso, metrics in daily_accum.items():
        row: dict[str, Any] = {"date": d_iso, "source": "apple_health_xml"}
        for key, vals in metrics.items():
            row[key] = round(sum(vals) / len(vals), 1)
        daily_metrics.append(row)

    return activities, daily_metrics


def parse_apple_health_zip(raw_bytes: bytes, lookback_days: int = 365) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        xml_names = [n for n in zf.namelist() if n.lower().endswith("export.xml")]
        if not xml_names:
            raise ValueError("ZIP archive does not contain apple_health_export/export.xml")
        with zf.open(xml_names[0]) as fh:
            return parse_apple_health_xml_stream(fh, lookback_days=lookback_days)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def parse_gpx_bytes(raw_bytes: bytes, filename: str = "run.gpx") -> list[dict[str, Any]]:
    """Parse a GPX file into a normalized running activity with per-km splits & HR."""
    root = ET.fromstring(raw_bytes)
    ns_strip = lambda t: t.split("}", 1)[-1] if "}" in t else t

    name = filename.rsplit(".", 1)[0]
    pts: list[tuple[float, float, float | None, datetime | None, float | None]] = []

    for elem in root.iter():
        tag = ns_strip(elem.tag)
        if tag == "name" and elem.text and elem.text.strip():
            name = elem.text.strip()
        elif tag == "trkpt":
            lat = float(elem.attrib["lat"])
            lon = float(elem.attrib["lon"])
            ele = None
            dt = None
            hr = None
            for child in elem.iter():
                ctag = ns_strip(child.tag)
                if ctag == "ele" and child.text:
                    ele = float(child.text)
                elif ctag == "time" and child.text:
                    iso_t, _ = _parse_iso_dt(child.text)
                    dt = datetime.fromisoformat(iso_t)
                elif ctag == "hr" and child.text:
                    hr = float(child.text)
            pts.append((lat, lon, ele, dt, hr))

    if len(pts) < 2:
        raise ValueError("GPX file contains fewer than 2 trackpoints")

    total_dist = 0.0
    elev_gain = 0.0
    hr_vals: list[float] = []
    splits: list[dict[str, Any]] = []
    split_start_dist = 0.0
    split_start_time = pts[0][3]
    split_idx = 1
    split_hrs: list[float] = []
    split_elev_gain = 0.0
    split_elev_loss = 0.0

    if pts[0][4] is not None:
        split_hrs.append(pts[0][4])

    for idx in range(1, len(pts)):
        lat1, lon1, ele1, _t1, hr1 = pts[idx - 1]
        lat2, lon2, ele2, t2, hr2 = pts[idx]
        d = _haversine_m(lat1, lon1, lat2, lon2)
        total_dist += d
        if ele1 is not None and ele2 is not None:
            ele_diff = ele2 - ele1
            if ele_diff > 0:
                elev_gain += ele_diff
                split_elev_gain += ele_diff
            elif ele_diff < 0:
                split_elev_loss += abs(ele_diff)
        if hr1 is not None and idx == 1:
            hr_vals.append(hr1)
        if hr2 is not None:
            hr_vals.append(hr2)
            split_hrs.append(hr2)

        if total_dist - split_start_dist >= 1000.0 and t2 and split_start_time:
            sp_dist = total_dist - split_start_dist
            sp_dur = max(1.0, (t2 - split_start_time).total_seconds())
            splits.append(
                {
                    "split": split_idx,
                    "label": f"Km {split_idx}",
                    "kind": "km",
                    "distance_m": round(sp_dist, 1),
                    "duration_s": round(sp_dur, 1),
                    "pace_sec_km": round(sp_dur / (sp_dist / 1000.0), 1),
                    "avg_hr": round(sum(split_hrs) / len(split_hrs), 1) if split_hrs else None,
                    "max_hr": round(max(split_hrs), 1) if split_hrs else None,
                    "elev_gain_m": round(split_elev_gain, 1),
                    "elev_loss_m": round(split_elev_loss, 1),
                }
            )
            split_idx += 1
            split_start_dist = total_dist
            split_start_time = t2
            split_hrs = []
            split_elev_gain = 0.0
            split_elev_loss = 0.0

    rem_dist = total_dist - split_start_dist
    if rem_dist >= 80.0 and pts[-1][3] and split_start_time:
        sp_dur = max(1.0, (pts[-1][3] - split_start_time).total_seconds())
        splits.append(
            {
                "split": split_idx,
                "label": f"Km {split_idx} ({rem_dist / 1000.0:.2f}k)",
                "kind": "km",
                "distance_m": round(rem_dist, 1),
                "duration_s": round(sp_dur, 1),
                "pace_sec_km": round(sp_dur / (rem_dist / 1000.0), 1),
                "avg_hr": round(sum(split_hrs) / len(split_hrs), 1) if split_hrs else None,
                "max_hr": round(max(split_hrs), 1) if split_hrs else None,
                "elev_gain_m": round(split_elev_gain, 1),
                "elev_loss_m": round(split_elev_loss, 1),
            }
        )

    start_dt = pts[0][3] or datetime.now(timezone.utc)
    end_dt = pts[-1][3] or start_dt
    duration_s = max(1, int(round((end_dt - start_dt).total_seconds())))
    start_iso = start_dt.replace(microsecond=0).isoformat()
    local_date = start_dt.date().isoformat()
    avg_pace = (duration_s / (total_dist / 1000.0)) if total_dist > 50 else None
    digest = hashlib.sha1(raw_bytes[:2048]).hexdigest()[:12]

    return [
        {
            "external_uid": f"gpx-{local_date}-{digest}",
            "source": "gpx_upload",
            "sport_type": "running",
            "is_running": True,
            "is_indoor": False,
            "name": name,
            "start_time": start_iso,
            "local_date": local_date,
            "duration_s": duration_s,
            "distance_m": round(total_dist, 1),
            "avg_pace_sec_km": round(avg_pace, 1) if avg_pace else None,
            "avg_hr": round(sum(hr_vals) / len(hr_vals), 1) if hr_vals else None,
            "max_hr": round(max(hr_vals), 1) if hr_vals else None,
            "active_kcal": None,
            "elevation_gain_m": round(elev_gain, 1),
            "avg_cadence": None,
            "splits": splits,
            "hr_series": _downsample_series(hr_vals),
        }
    ]


def parse_fit_activity_bytes(raw_bytes: bytes, filename: str = "activity.fit") -> list[dict[str, Any]]:
    """Lightweight pure-Python FIT header check & activity summary extractor."""
    if len(raw_bytes) < 16 or raw_bytes[8:12] != b".FIT":
        raise ValueError("Invalid .FIT file header")
    # Basic record-stream scan for FIT activity sessions or fall back to metadata error if workout-only
    # FIT epoch starts 1989-12-31T00:00:00Z
    fit_epoch = datetime(1989, 12, 31, tzinfo=timezone.utc)
    header_size = raw_bytes[0]
    data_size = struct.unpack_from("<I", raw_bytes, 4)[0]
    end = min(len(raw_bytes) - 2, header_size + data_size)
    pos = header_size
    defs: dict[int, tuple[int, str, list[tuple[int, int, int]]]] = {}
    base_sizes = {0: 1, 1: 1, 2: 1, 3: 2, 4: 2, 5: 4, 6: 4, 7: 1, 8: 4, 9: 8, 10: 1, 11: 2, 12: 4, 13: 1, 14: 8, 15: 8, 16: 8}

    session_data: dict[int, int] = {}
    while pos < end:
        hdr = raw_bytes[pos]
        pos += 1
        if hdr & 0x80:
            continue
        is_def = bool(hdr & 0x40)
        has_dev = bool(hdr & 0x20)
        lmt = hdr & 0x0F
        if is_def:
            if pos + 5 > end:
                break
            _res, arch = raw_bytes[pos], raw_bytes[pos + 1]
            endian = ">" if arch == 1 else "<"
            gmn = struct.unpack_from(f"{endian}H", raw_bytes, pos + 2)[0]
            nf = raw_bytes[pos + 4]
            pos += 5
            fields = []
            for _ in range(nf):
                if pos + 3 > end:
                    break
                fields.append((raw_bytes[pos], raw_bytes[pos + 1], raw_bytes[pos + 2]))
                pos += 3
            if has_dev and pos < end:
                ndf = raw_bytes[pos]
                pos += 1 + ndf * 3
            defs[lmt] = (gmn, endian, fields)
        else:
            if lmt not in defs:
                break
            gmn, endian, fields = defs[lmt]
            parsed: dict[int, int] = {}
            for fnum, fsize, btype in fields:
                if pos + fsize > end:
                    pos = end
                    break
                chunk = raw_bytes[pos : pos + fsize]
                pos += fsize
                bt = btype & 0x1F
                if bt in {0, 2, 10, 13}:
                    parsed[fnum] = chunk[0]
                elif bt in {4, 11} and fsize == 2:
                    parsed[fnum] = struct.unpack_from(f"{endian}H", chunk)[0]
                elif bt in {6, 12} and fsize == 4:
                    parsed[fnum] = struct.unpack_from(f"{endian}I", chunk)[0]
                elif bt == 1 and fsize == 1:
                    parsed[fnum] = struct.unpack_from(f"{endian}b", chunk)[0]
                elif bt == 3 and fsize == 2:
                    parsed[fnum] = struct.unpack_from(f"{endian}h", chunk)[0]
                elif bt == 5 and fsize == 4:
                    parsed[fnum] = struct.unpack_from(f"{endian}i", chunk)[0]
                elif bt in base_sizes:
                    pass
            if gmn == 18:  # session message
                session_data = parsed

    if not session_data:
        raise ValueError("No FIT session summary found in file")

    ts_raw = session_data.get(2, 0)
    start_dt = (fit_epoch + timedelta(seconds=ts_raw)) if ts_raw > 100_000_000 else datetime.now(timezone.utc)
    dur_ms = session_data.get(7, 0) or session_data.get(8, 0)
    duration_s = max(1, int(round(dur_ms / 1000.0))) if dur_ms > 0 else 1800
    dist_cm = session_data.get(9, 0)
    dist_m = round(dist_cm / 100.0, 1) if dist_cm > 0 else 0.0
    avg_hr = float(session_data[16]) if session_data.get(16) and session_data[16] < 240 else None
    max_hr = float(session_data[17]) if session_data.get(17) and session_data[17] < 250 else None
    digest = hashlib.sha1(raw_bytes[:1024]).hexdigest()[:12]
    avg_pace = (duration_s / (dist_m / 1000.0)) if dist_m > 100 else None

    return [
        {
            "external_uid": f"fit-{start_dt.date().isoformat()}-{digest}",
            "source": "fit_upload",
            "sport_type": "running",
            "is_running": True,
            "is_indoor": False,
            "name": filename.rsplit(".", 1)[0],
            "start_time": start_dt.replace(microsecond=0).isoformat(),
            "local_date": start_dt.date().isoformat(),
            "duration_s": duration_s,
            "distance_m": dist_m,
            "avg_pace_sec_km": round(avg_pace, 1) if avg_pace else None,
            "avg_hr": avg_hr,
            "max_hr": max_hr,
            "active_kcal": float(session_data[11]) if session_data.get(11) else None,
            "elevation_gain_m": float(session_data[22]) if session_data.get(22) else None,
            "avg_cadence": None,
            "splits": [],
            "hr_series": [],
        }
    ]


def ingest_activities_and_metrics(
    db: Session,
    activities_in: list[dict[str, Any]],
    daily_metrics_in: list[dict[str, Any]],
    profile: AthleteProfile,
) -> dict[str, Any]:
    """Idempotently upsert Activities and DailyReadiness metrics, then re-evaluate readiness & adaptations."""
    now_iso = utc_now_iso()
    created_acts = 0
    updated_acts = 0
    matched_workouts = 0

    for item in activities_in:
        uid = item["external_uid"]
        existing = db.query(Activity).filter(Activity.external_uid == uid).first()
        load = compute_activity_load(
            item["sport_type"],
            int(item.get("duration_s") or 0),
            item.get("avg_hr"),
            profile.max_hr,
            profile.resting_hr,
            item.get("rpe"),
        )
        if existing is None:
            act = Activity(
                id=new_id("act"),
                external_uid=uid,
                source=item.get("source", "manual"),
                sport_type=item["sport_type"],
                is_running=bool(item["is_running"]),
                is_indoor=bool(item.get("is_indoor", False)),
                name=item.get("name", "Workout"),
                start_time=item["start_time"],
                local_date=item["local_date"],
                duration_s=int(item.get("duration_s") or 0),
                distance_m=float(item.get("distance_m") or 0.0),
                avg_pace_sec_km=item.get("avg_pace_sec_km"),
                avg_hr=item.get("avg_hr"),
                max_hr=item.get("max_hr"),
                active_kcal=item.get("active_kcal"),
                elevation_gain_m=item.get("elevation_gain_m"),
                avg_cadence=item.get("avg_cadence"),
                splits_json=json.dumps(item.get("splits") or []),
                laps_json=json.dumps(item.get("laps") or []),
                hr_series_json=json.dumps(item.get("hr_series") or []),
                training_load=load,
                created_at=now_iso,
                updated_at=now_iso,
            )
            db.add(act)
            db.flush()
            created_acts += 1
            if match_activity_to_workout(db, act, profile):
                matched_workouts += 1
        else:
            # Update telemetry if richer payload arrives for same external_uid
            if item.get("avg_hr") and not existing.avg_hr:
                existing.avg_hr = item["avg_hr"]
            if item.get("max_hr") and not existing.max_hr:
                existing.max_hr = item["max_hr"]
            if item.get("elevation_gain_m") is not None and not existing.elevation_gain_m:
                existing.elevation_gain_m = item["elevation_gain_m"]
            if item.get("avg_cadence") and not existing.avg_cadence:
                existing.avg_cadence = item["avg_cadence"]
            if item.get("active_kcal") is not None and not existing.active_kcal:
                existing.active_kcal = item["active_kcal"]

            splits_updated = False
            new_splits = item.get("splits") or []
            if new_splits:
                new_has_km = any(isinstance(s, dict) and s.get("kind") == "km" for s in new_splits)
                try:
                    old_list = json.loads(existing.splits_json or "[]")
                except json.JSONDecodeError:
                    old_list = []
                old_has_km = isinstance(old_list, list) and any(
                    isinstance(s, dict) and s.get("kind") == "km" for s in old_list
                )
                if not old_list or (new_has_km and not old_has_km):
                    existing.splits_json = json.dumps(new_splits)
                    splits_updated = True

            if item.get("laps") and getattr(existing, "laps_json", "[]") in {"[]", "", None}:
                existing.laps_json = json.dumps(item["laps"])
            if item.get("hr_series") and existing.hr_series_json in {"[]", ""}:
                existing.hr_series_json = json.dumps(item["hr_series"])
            existing.training_load = load
            existing.updated_at = now_iso
            if splits_updated and existing.matched_workout_id:
                wo = db.get(PlannedWorkout, existing.matched_workout_id)
                if wo and wo.target_pace_sec_km:
                    eval_pace = _best_work_pace_from_splits(existing, wo)
                    if eval_pace:
                        existing.pace_delta_pct = round(
                            ((eval_pace - wo.target_pace_sec_km) / wo.target_pace_sec_km) * 100.0, 2
                        )
            updated_acts += 1

    metrics_upserted = 0
    for m in daily_metrics_in:
        d_iso = m["date"]
        row = db.get(DailyReadiness, d_iso)
        if row is None:
            row = DailyReadiness(date=d_iso, source=m.get("source", "import"), updated_at=now_iso)
            db.add(row)
        for field in ("hrv_ms", "resting_hr", "sleep_hours", "sleep_score", "vo2_max", "body_weight_kg"):
            if m.get(field) is not None:
                setattr(row, field, float(m[field]))
        row.updated_at = now_iso
        metrics_upserted += 1

    db.flush()
    recalculate_readiness_series(db, profile)
    proposals = evaluate_adaptations(db, profile)
    db.commit()

    return {
        "activities_created": created_acts,
        "activities_updated": updated_acts,
        "workouts_matched": matched_workouts,
        "metrics_upserted": metrics_upserted,
        "new_proposals": len(proposals),
    }

"""Export structured workouts to Intervals.icu DSL, binary Garmin .FIT, and Watch/Treadmill cards."""

from __future__ import annotations

import json
import struct
from typing import Any

from ..models import AthleteProfile, PlannedWorkout
from .vdot import format_duration, format_pace, pace_to_treadmill

_FIT_CRC_TABLE = (
    0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
    0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400,
)


def fit_crc16(data: bytes) -> int:
    """Compute official Garmin FIT 16-bit CRC across `data`."""
    crc = 0
    for byte in data:
        tmp = _FIT_CRC_TABLE[crc & 0xF]
        crc = (crc >> 4) & 0x0FFF
        crc = crc ^ tmp ^ _FIT_CRC_TABLE[byte & 0xF]
        tmp = _FIT_CRC_TABLE[crc & 0xF]
        crc = (crc >> 4) & 0x0FFF
        crc = crc ^ tmp ^ _FIT_CRC_TABLE[(byte >> 4) & 0xF]
    return crc & 0xFFFF


def parse_steps(workout: PlannedWorkout) -> list[dict[str, Any]]:
    try:
        steps = json.loads(workout.steps_json or "[]")
        return steps if isinstance(steps, list) else []
    except json.JSONDecodeError:
        return []


def _format_step_duration_dsl(step: dict[str, Any], unit_system: str) -> str:
    dtype = step.get("duration_type", "open")
    val = float(step.get("duration_value") or 0)
    if dtype == "distance_m" and val > 0:
        if unit_system == "mi" and val >= 1600 and abs(val - 1609.34) < 50:
            return "1mi"
        if val >= 1000 and val % 1000 == 0:
            return f"{int(val // 1000)}km"
        if val >= 1000:
            return f"{round(val / 1000.0, 2)}km"
        return f"{int(round(val))}mtr"
    if dtype == "time_s" and val > 0:
        secs = int(round(val))
        if secs % 60 == 0:
            return f"{secs // 60}m"
        if secs >= 60:
            return f"{secs // 60}m{secs % 60}s"
        return f"{secs}s"
    return "Press Lap"


def _format_step_target_dsl(
    step: dict[str, Any],
    workout: PlannedWorkout,
    profile: AthleteProfile,
) -> str:
    kind = step.get("kind", "steady")
    is_easy_kind = kind in {"easy", "recovery", "steady", "warmup", "cooldown"} and not workout.is_quality_session
    if is_easy_kind and profile.easy_target_mode == "open":
        return "Z1-Z2 HR" if step.get("target_hr_zone") else ""
    if is_easy_kind and profile.easy_target_mode == "hr_zone2":
        z = step.get("target_hr_zone") or 2
        return f"Z{z} HR"

    ttype = step.get("target_type", "open")
    if ttype == "pace":
        fast_s = step.get("target_pace_fast_sec_km")
        slow_s = step.get("target_pace_slow_sec_km")
        if fast_s and slow_s:
            unit = profile.unit_system
            factor = 1.609344 if unit == "mi" else 1.0
            f_min, f_sec = divmod(int(round(fast_s * factor)), 60)
            s_min, s_sec = divmod(int(round(slow_s * factor)), 60)
            suffix = "/mi" if unit == "mi" else "/km"
            return f"{f_min}:{f_sec:02d}-{s_min}:{s_sec:02d}{suffix} Pace"
        if fast_s:
            return f"{format_pace(fast_s, profile.unit_system)} Pace"
    if ttype == "hr_zone" and step.get("target_hr_zone"):
        return f"Z{int(step['target_hr_zone'])} HR"
    return ""


def workout_to_intervals_dsl(workout: PlannedWorkout, profile: AthleteProfile) -> str:
    """Serialize canonical steps_json into Intervals.icu Run workout markdown syntax."""
    steps = parse_steps(workout)
    if workout.category in {"strength", "mobility"}:
        return workout.description or workout.title

    lines: list[str] = []
    for step in steps:
        if step.get("repeat_count") and isinstance(step.get("steps"), list):
            lines.append("")
            lines.append(f"Main Set {int(step['repeat_count'])}x")
            for sub in step["steps"]:
                dur = _format_step_duration_dsl(sub, profile.unit_system)
                tgt = _format_step_target_dsl(sub, workout, profile)
                lbl = sub.get("label") or ""
                part = f"- {dur} {tgt}".strip()
                if lbl and lbl.lower() not in part.lower():
                    part = f"{part} {lbl}".strip()
                lines.append(part)
            lines.append("")
            continue

        kind = step.get("kind", "steady")
        if kind == "warmup":
            lines.append("Warmup")
        elif kind == "cooldown":
            lines.append("Cooldown")
        dur = _format_step_duration_dsl(step, profile.unit_system)
        tgt = _format_step_target_dsl(step, workout, profile)
        lines.append(f"- {dur} {tgt}".strip())

    cleaned = "\n".join(line for i, line in enumerate(lines) if not (line == "" and (i == 0 or lines[i - 1] == "")))
    return cleaned.strip() or f"- {max(10, workout.planned_duration_min or 30)}m Z2 HR"


def _flatten_steps_for_fit(steps: list[dict[str, Any]], workout: PlannedWorkout, profile: AthleteProfile) -> list[dict[str, Any]]:
    """Flatten nested repeat blocks into FIT workout_step sequence with repeat_until_steps_cmplt."""
    flat: list[dict[str, Any]] = []
    for step in steps:
        if step.get("repeat_count") and isinstance(step.get("steps"), list):
            start_idx = len(flat)
            for sub in step["steps"]:
                flat.append(_to_fit_step_dict(sub, workout, profile))
            flat.append(
                {
                    "name": f"Repeat {int(step['repeat_count'])}x",
                    "intensity": 0,  # active
                    "duration_type": 6,  # repeat_until_steps_cmplt
                    "duration_value": start_idx,
                    "target_type": 2,  # open
                    "target_value": int(step["repeat_count"]),
                    "custom_low": 0,
                    "custom_high": 0,
                }
            )
        else:
            flat.append(_to_fit_step_dict(step, workout, profile))
    if not flat:
        flat.append(
            {
                "name": workout.title[:15],
                "intensity": 0,
                "duration_type": 0,
                "duration_value": max(600, workout.planned_duration_min * 60) * 1000,
                "target_type": 2,
                "target_value": 0,
                "custom_low": 0,
                "custom_high": 0,
            }
        )
    return flat


def _to_fit_step_dict(step: dict[str, Any], workout: PlannedWorkout, profile: AthleteProfile) -> dict[str, Any]:
    kind = step.get("kind", "steady")
    intensity_map = {"warmup": 2, "cooldown": 3, "recovery": 1, "rest": 1}
    intensity = intensity_map.get(kind, 0)

    dtype_raw = step.get("duration_type", "open")
    dval = float(step.get("duration_value") or 0)
    if dtype_raw == "time_s" and dval > 0:
        fit_dur_type = 0  # time (ms)
        fit_dur_val = int(round(dval * 1000))
    elif dtype_raw == "distance_m" and dval > 0:
        fit_dur_type = 1  # distance (cm)
        fit_dur_val = int(round(dval * 100))
    else:
        fit_dur_type = 5  # open
        fit_dur_val = 0

    is_easy_kind = kind in {"easy", "recovery", "steady", "warmup", "cooldown"} and not workout.is_quality_session
    if is_easy_kind and profile.easy_target_mode == "open":
        return {
            "name": (step.get("label") or kind)[:15],
            "intensity": intensity,
            "duration_type": fit_dur_type,
            "duration_value": fit_dur_val,
            "target_type": 2,
            "target_value": 0,
            "custom_low": 0,
            "custom_high": 0,
        }

    if is_easy_kind and profile.easy_target_mode == "hr_zone2":
        return {
            "name": (step.get("label") or kind)[:15],
            "intensity": intensity,
            "duration_type": fit_dur_type,
            "duration_value": fit_dur_val,
            "target_type": 1,  # heart_rate zone
            "target_value": int(step.get("target_hr_zone") or 2),
            "custom_low": 0,
            "custom_high": 0,
        }

    ttype = step.get("target_type", "open")
    fast_s = step.get("target_pace_fast_sec_km")
    slow_s = step.get("target_pace_slow_sec_km")
    if ttype == "pace" and fast_s and slow_s:
        # FIT speed custom target is mm/s (1_000_000 / sec_per_km); slower pace = lower speed
        low_mms = int(round(1_000_000.0 / max(120.0, float(slow_s))))
        high_mms = int(round(1_000_000.0 / max(120.0, float(fast_s))))
        return {
            "name": (step.get("label") or kind)[:15],
            "intensity": intensity,
            "duration_type": fit_dur_type,
            "duration_value": fit_dur_val,
            "target_type": 0,  # speed
            "target_value": 0,
            "custom_low": low_mms,
            "custom_high": max(low_mms + 50, high_mms),
        }

    if ttype == "hr_zone" and step.get("target_hr_zone"):
        return {
            "name": (step.get("label") or kind)[:15],
            "intensity": intensity,
            "duration_type": fit_dur_type,
            "duration_value": fit_dur_val,
            "target_type": 1,
            "target_value": int(step["target_hr_zone"]),
            "custom_low": 0,
            "custom_high": 0,
        }

    return {
        "name": (step.get("label") or kind)[:15],
        "intensity": intensity,
        "duration_type": fit_dur_type,
        "duration_value": fit_dur_val,
        "target_type": 2,
        "target_value": 0,
        "custom_low": 0,
        "custom_high": 0,
    }


def _fit_string(text: str, length: int) -> bytes:
    raw = text.encode("ascii", errors="ignore")[: max(1, length - 1)]
    return raw + b"\x00" * (length - len(raw))


def workout_to_fit_bytes(workout: PlannedWorkout, profile: AthleteProfile) -> bytes:
    """Encode a PlannedWorkout into a spec-compliant binary Garmin .FIT workout file."""
    steps = _flatten_steps_for_fit(parse_steps(workout), workout, profile)
    payload = bytearray()

    # Local msg 0: file_id (global 0) -> type(0,enum), manufacturer(1,uint16), product(2,uint16), serial(3,uint32z)
    payload.extend(struct.pack("<BBBHBB", 0x40, 0, 0, 0, 4, 0))
    payload.extend(bytes([0, 1, 0x00, 1, 2, 0x84, 2, 2, 0x84, 3, 4, 0x8C]))
    payload.extend(struct.pack("<BBHHI", 0x00, 5, 1, 1, 123456))  # file_type=5 (workout)

    # Local msg 1: workout (global 26) -> sport(4,enum), num_valid_steps(6,uint16), wkt_name(8,string[24])
    payload.extend(struct.pack("<BBBHBB", 0x41, 0, 0, 26, 3, 0))
    payload.extend(bytes([4, 1, 0x00, 6, 2, 0x84, 8, 24, 0x07]))
    payload.extend(struct.pack("<BBH24s", 0x01, 1, len(steps), _fit_string(workout.title, 24)))  # sport=1 (running)

    # Local msg 2: workout_step (global 27) ->
    #   message_index(254,uint16), wkt_step_name(0,string[16]), duration_type(1,enum), duration_value(2,uint32),
    #   target_type(3,enum), target_value(4,uint32), custom_target_value_low(5,uint32),
    #   custom_target_value_high(6,uint32), intensity(7,enum)
    payload.extend(struct.pack("<BBBHBB", 0x42, 0, 0, 27, 9, 0))
    payload.extend(
        bytes(
            [
                254, 2, 0x84,
                0, 16, 0x07,
                1, 1, 0x00,
                2, 4, 0x86,
                3, 1, 0x00,
                4, 4, 0x86,
                5, 4, 0x86,
                6, 4, 0x86,
                7, 1, 0x00,
            ]
        )
    )

    for idx, st in enumerate(steps):
        payload.extend(
            struct.pack(
                "<BH16sBIIIIIB",
                0x02,
                idx,
                _fit_string(str(st["name"]), 16),
                int(st["duration_type"]),
                int(st["duration_value"]),
                int(st["target_type"]),
                int(st["target_value"]),
                int(st["custom_low"]),
                int(st["custom_high"]),
                int(st["intensity"]),
            )
        )

    data_bytes = bytes(payload)
    header_12 = struct.pack("<BBHI4s", 14, 0x20, 2132, len(data_bytes), b".FIT")
    header_crc = struct.pack("<H", fit_crc16(header_12))
    body = header_12 + header_crc + data_bytes
    file_crc = struct.pack("<H", fit_crc16(body))
    return body + file_crc


def workout_to_watch_card(workout: PlannedWorkout, profile: AthleteProfile) -> dict[str, Any]:
    """Generate human-readable Apple Watch Custom Workout steps + Treadmill speeds + Intervals DSL."""
    steps = parse_steps(workout)
    unit = profile.unit_system
    incline = profile.treadmill_incline_pct

    def fmt_step_line(st: dict[str, Any]) -> dict[str, Any]:
        dtype = st.get("duration_type", "open")
        dval = float(st.get("duration_value") or 0)
        if dtype == "distance_m" and dval > 0:
            dur_lbl = (
                f"{round(dval / 1609.344, 2)} mi"
                if unit == "mi" and dval >= 800
                else (f"{round(dval / 1000.0, 2)} km" if dval >= 1000 else f"{int(round(dval))} m")
            )
        elif dtype == "time_s" and dval > 0:
            dur_lbl = format_duration(dval)
        else:
            dur_lbl = "Open / Lap"

        fast_s = st.get("target_pace_fast_sec_km")
        slow_s = st.get("target_pace_slow_sec_km")
        pace_lbl = "Open / Effort"
        tm = None
        if fast_s and slow_s:
            pace_lbl = f"{format_pace(fast_s, unit)} – {format_pace(slow_s, unit)}"
            tm = pace_to_treadmill((fast_s + slow_s) / 2.0, incline)
        elif st.get("target_hr_zone"):
            pace_lbl = f"HR Zone {st['target_hr_zone']}"

        return {
            "kind": st.get("kind", "steady"),
            "label": st.get("label") or st.get("kind", "Step").title(),
            "duration": dur_lbl,
            "target": pace_lbl,
            "treadmill": tm,
        }

    watch_steps = []
    for st in steps:
        if st.get("repeat_count") and isinstance(st.get("steps"), list):
            watch_steps.append(
                {
                    "repeat_count": int(st["repeat_count"]),
                    "steps": [fmt_step_line(sub) for sub in st["steps"]],
                }
            )
        else:
            watch_steps.append(fmt_step_line(st))

    main_tm = pace_to_treadmill(workout.target_pace_sec_km or 360, incline) if workout.target_pace_sec_km else None
    return {
        "workout_id": workout.id,
        "title": workout.title,
        "scheduled_date": workout.scheduled_date,
        "unit_system": unit,
        "treadmill_default": main_tm,
        "steps": watch_steps,
        "intervals_dsl": workout_to_intervals_dsl(workout, profile),
        "apple_watch_tip": (
            "Auto-sync via Intervals.icu + Intervals Companion/Watchletic (WorkoutKit), "
            "or create as a Custom Workout in Apple Watch Workout → Running."
        ),
    }

"""Runna-style periodised training plan generator across 9 plan types."""

from __future__ import annotations

from datetime import date, timedelta
import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import AthleteProfile, PlanWeek, PlannedWorkout, TrainingPlan, new_id, utc_now_iso
from .strength_library import build_strength_or_mobility_spec
from .vdot import format_pace, predict_race_time, training_paces, vdot_from_performance

PLAN_TYPE_SPECS: dict[str, dict[str, Any]] = {
    "race_5k": {"label": "5K Race Plan", "distance_m": 5000, "default_weeks": 8, "min_weeks": 4, "max_weeks": 16, "taper_weeks": 1, "default_start_km": 22.0, "peak_cap_km": 68.0},
    "race_10k": {"label": "10K Race Plan", "distance_m": 10000, "default_weeks": 10, "min_weeks": 6, "max_weeks": 18, "taper_weeks": 1, "default_start_km": 26.0, "peak_cap_km": 82.0},
    "race_10m": {"label": "10 Mile Race Plan", "distance_m": 16093, "default_weeks": 12, "min_weeks": 6, "max_weeks": 20, "taper_weeks": 2, "default_start_km": 30.0, "peak_cap_km": 92.0},
    "race_half": {"label": "Half Marathon Plan", "distance_m": 21098, "default_weeks": 12, "min_weeks": 8, "max_weeks": 20, "taper_weeks": 2, "default_start_km": 32.0, "peak_cap_km": 105.0},
    "race_marathon": {"label": "Marathon Plan", "distance_m": 42195, "default_weeks": 16, "min_weeks": 10, "max_weeks": 24, "taper_weeks": 3, "default_start_km": 40.0, "peak_cap_km": 130.0},
    "base_build": {"label": "Base Building Plan", "distance_m": 10000, "default_weeks": 8, "min_weeks": 4, "max_weeks": 16, "taper_weeks": 0, "default_start_km": 22.0, "peak_cap_km": 90.0},
    "maintenance": {"label": "Run Maintenance", "distance_m": 10000, "default_weeks": 8, "min_weeks": 4, "max_weeks": 24, "taper_weeks": 0, "default_start_km": 25.0, "peak_cap_km": 80.0},
    "return_to_running": {"label": "Return to Running", "distance_m": 5000, "default_weeks": 6, "min_weeks": 4, "max_weeks": 12, "taper_weeks": 0, "default_start_km": 10.0, "peak_cap_km": 35.0},
    "couch_to_5k": {"label": "New to Running (C25K)", "distance_m": 5000, "default_weeks": 8, "min_weeks": 6, "max_weeks": 12, "taper_weeks": 0, "default_start_km": 8.0, "peak_cap_km": 22.0},
}

DIFFICULTY_FACTOR = {"balanced": 1.00, "challenging": 1.12, "intense": 1.24}
PROGRESSION_RATE = {"conservative": 0.045, "steady": 0.075, "progressive": 0.105}


def week_effective_vdot(
    base_vdot: float,
    goal_vdot: float | None,
    week_num: int,
    num_weeks: int,
) -> float:
    """Compute progressive effective VDOT for `week_num`, starting safely at `base_vdot`."""
    if not goal_vdot or goal_vdot <= base_vdot or num_weeks <= 1:
        return round(float(base_vdot), 2)
    max_safe_lift = min(4.5, 0.45 * max(1, num_weeks - 1))
    lift = min(goal_vdot - base_vdot, max_safe_lift)
    frac = max(0.0, min(1.0, (week_num - 1) / float(max(1, num_weeks - 1))))
    return round(float(base_vdot) + lift * frac, 2)


def compute_goal_summary(plan: TrainingPlan) -> dict[str, Any]:
    """Summarize goal race target vs current predicted finish, pace, feasibility & progress."""
    pred_s = int(plan.predicted_race_time_s or predict_race_time(plan.current_vdot, plan.target_distance_m))
    goal_s = int(plan.target_time_s or pred_s)
    dist_km = max(0.5, plan.target_distance_m / 1000.0)
    goal_pace_sec_km = int(round(goal_s / dist_km))
    pred_pace_sec_km = int(round(pred_s / dist_km))
    goal_vdot = vdot_from_performance(plan.target_distance_m, goal_s)
    gap_seconds = pred_s - goal_s
    vdot_gap = max(0.0, round(goal_vdot - float(plan.current_vdot), 2))

    if gap_seconds <= 10:
        feasibility = "on_track"
    elif vdot_gap <= 3.0:
        feasibility = "achievable"
    elif vdot_gap <= 5.5:
        feasibility = "stretch"
    else:
        feasibility = "ambitious"

    if gap_seconds <= 0:
        progress_pct = 100
    else:
        total_span = max(0.5, goal_vdot - float(plan.baseline_vdot))
        gained = max(0.0, float(plan.current_vdot) - float(plan.baseline_vdot))
        progress_pct = min(99, max(0, int(round((gained / total_span) * 100.0))))

    return {
        "target_distance_m": plan.target_distance_m,
        "target_time_s": goal_s,
        "predicted_time_s": pred_s,
        "gap_seconds": gap_seconds,
        "goal_pace_sec_km": goal_pace_sec_km,
        "predicted_pace_sec_km": pred_pace_sec_km,
        "goal_vdot": round(goal_vdot, 1),
        "current_vdot": round(float(plan.current_vdot), 1),
        "feasibility": feasibility,
        "progress_pct": progress_pct,
    }


def _step(
    kind: str,
    label: str,
    duration_type: str,
    duration_value: float,
    target_type: str = "open",
    fast_s: int | None = None,
    slow_s: int | None = None,
    hr_zone: int | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "label": label,
        "duration_type": duration_type,
        "duration_value": duration_value,
        "target_type": target_type,
        "target_pace_fast_sec_km": fast_s,
        "target_pace_slow_sec_km": slow_s,
        "target_hr_zone": hr_zone,
    }


def _pick_run_weekdays(available: list[int], days_per_week: int, long_day: int) -> list[int]:
    """Select well-spaced running weekdays prioritizing the chosen long run day."""
    clean = sorted({d % 7 for d in available if 0 <= d <= 6})
    if long_day not in clean:
        clean.append(long_day)
        clean.sort()
    if len(clean) < days_per_week:
        for fallback in [6, 1, 3, 5, 0, 2, 4]:
            if fallback not in clean:
                clean.append(fallback)
            if len(clean) >= days_per_week:
                break
        clean.sort()
    if len(clean) == days_per_week:
        return clean

    others = [d for d in clean if d != long_day]
    chosen = [long_day]
    need = days_per_week - 1
    if need > 0 and others:
        # Spread selection across available days
        step = len(others) / float(need)
        used_idx: set[int] = set()
        for i in range(need):
            idx = min(len(others) - 1, int(round(i * step)))
            while idx in used_idx and idx + 1 < len(others):
                idx += 1
            used_idx.add(idx)
            chosen.append(others[idx])
        for d in others:
            if len(chosen) >= days_per_week:
                break
            if d not in chosen:
                chosen.append(d)
    return sorted(chosen[:days_per_week])


def _assign_phases_and_volumes(
    plan_type: str,
    num_weeks: int,
    starting_km: float,
    difficulty: str,
    progression: str,
) -> list[tuple[str, float, bool]]:
    """Compute (phase, target_volume_km, is_deload) per week."""
    spec = PLAN_TYPE_SPECS[plan_type]
    taper_w = min(spec["taper_weeks"], max(0, num_weeks // 4))
    is_race_plan = plan_type.startswith("race_") or plan_type == "couch_to_5k"
    rate = PROGRESSION_RATE.get(progression, 0.075)
    diff_mult = DIFFICULTY_FACTOR.get(difficulty, 1.0)
    cap_km = spec["peak_cap_km"] * diff_mult

    build_weeks = max(1, num_weeks - taper_w - (1 if is_race_plan else 0))
    if plan_type == "maintenance":
        rate = 0.015

    schedule: list[tuple[str, float, bool]] = []
    cur_load = max(6.0, starting_km)
    peak_km = cur_load

    for w_idx in range(num_weeks):
        w_num = w_idx + 1
        if is_race_plan and w_num == num_weeks:
            vol = round(max(6.0, peak_km * 0.45), 1)
            schedule.append(("race", vol, False))
            continue

        if taper_w > 0 and w_num > num_weeks - taper_w - (1 if is_race_plan else 0):
            taper_pos = w_num - (num_weeks - taper_w - (1 if is_race_plan else 0))
            factor = 0.78 if taper_pos == 1 else (0.64 if taper_pos == 2 else 0.55)
            vol = round(max(8.0, peak_km * factor), 1)
            schedule.append(("taper", vol, False))
            continue

        deload_cycle = 3 if plan_type in {"return_to_running", "couch_to_5k", "race_marathon"} else 4
        is_deload = (w_num % deload_cycle == 0) and (w_num < build_weeks)
        if is_deload:
            vol = round(max(6.0, cur_load * 0.76), 1)
            phase = "deload"
        else:
            if w_idx > 0:
                cur_load = min(cap_km, cur_load * (1.0 + rate))
            vol = round(cur_load, 1)
            peak_km = max(peak_km, vol)
            if w_num <= max(2, build_weeks // 3):
                phase = "base"
            elif w_num >= max(2, build_weeks - 1):
                phase = "peak"
            else:
                phase = "build"
        schedule.append((phase, vol, is_deload))

    return schedule


def _build_quality_workout(
    slot_kind: str,
    week_num: int,
    num_weeks: int,
    phase: str,
    dist_km: float,
    paces: dict[str, dict[str, int]],
    plan_type: str,
    terrain: str,
    unit: str,
    goal_race_pace_s: int | None = None,
) -> dict[str, Any]:
    """Build structured Runna-style workout specification with exact steps_json."""
    easy_p = paces["easy"]
    rec_p = paces["recovery"]
    thr_p = paces["threshold"]
    int_p = paces["interval"]
    rep_p = paces["repetition"]
    hm_p = paces["half_marathon"]
    mara_p = paces["marathon"]

    if slot_kind == "run_walk":
        reps = min(10, 4 + week_num)
        run_sec = min(300, 60 + (week_num - 1) * 35)
        walk_sec = max(45, 120 - (week_num - 1) * 10)
        if week_num >= num_weeks - 1 and plan_type == "couch_to_5k":
            steps = [
                _step("warmup", "Brisk Walk Warmup", "time_s", 300, "open"),
                _step("easy", "Continuous Steady Run", "time_s", 1680, "pace", easy_p["fast"], easy_p["slow"], 2),
                _step("cooldown", "Walk Cooldown", "time_s", 300, "open"),
            ]
            return {
                "workout_type": "easy",
                "title": "Continuous Milestone Run",
                "subtitle": "28 min steady aerobic run",
                "description": "Focus on relaxed cadence and conversational breathing throughout.",
                "target_pace_sec_km": easy_p["target"],
                "target_pace_fast_sec_km": easy_p["fast"],
                "target_pace_slow_sec_km": easy_p["slow"],
                "is_quality_session": False,
                "steps": steps,
                "duration_min": 38,
            }
        steps = [
            _step("warmup", "Brisk Walk Warmup", "time_s", 300, "open"),
            {
                "repeat_count": reps,
                "steps": [
                    _step("run_walk", "Easy Run", "time_s", run_sec, "pace", easy_p["fast"], easy_p["slow"], 2),
                    _step("recovery", "Brisk Walk", "time_s", walk_sec, "open", None, None, 1),
                ],
            },
            _step("cooldown", "Walk Cooldown", "time_s", 300, "open"),
        ]
        dur = int(round((600 + reps * (run_sec + walk_sec)) / 60.0))
        return {
            "workout_type": "run_walk",
            "title": f"Run/Walk Progression ({reps}x)",
            "subtitle": f"{reps}x ({run_sec // 60}m{run_sec % 60:02d}s run / {walk_sec}s walk)",
            "description": "Keep the run segments comfortably conversational. Walk tall on recoveries.",
            "target_pace_sec_km": easy_p["target"],
            "target_pace_fast_sec_km": easy_p["fast"],
            "target_pace_slow_sec_km": easy_p["slow"],
            "is_quality_session": False,
            "steps": steps,
            "duration_min": dur,
        }

    if slot_kind == "intervals":
        if terrain == "hilly" and week_num % 2 == 1 and phase in {"base", "build"}:
            reps = min(8, 5 + week_num // 3)
            steps = [
                _step("warmup", "Easy Warmup", "distance_m", 2000, "pace", easy_p["fast"], easy_p["slow"], 2),
                {
                    "repeat_count": reps,
                    "steps": [
                        _step("hills", "Strong Uphill Effort", "time_s", 60, "pace", thr_p["fast"], int_p["slow"], 4),
                        _step("recovery", "Jog Down Recovery", "time_s", 90, "pace", rec_p["fast"], rec_p["slow"], 1),
                    ],
                },
                _step("cooldown", "Easy Cooldown", "distance_m", 1500, "pace", easy_p["fast"], easy_p["slow"], 2),
            ]
            return {
                "workout_type": "hills",
                "title": f"Hill Repeats ({reps}x 60s)",
                "subtitle": f"2km WU + {reps}x 60s uphill drive / 90s jog down + CD",
                "description": "Drive knees, quick arms, lean slightly from the ankles. Target effort over raw pace.",
                "target_pace_sec_km": int_p["target"],
                "target_pace_fast_sec_km": int_p["fast"],
                "target_pace_slow_sec_km": thr_p["slow"],
                "is_quality_session": True,
                "steps": steps,
                "duration_min": max(35, int(round(dist_km * (easy_p["target"] / 60.0)))),
            }

        variant = week_num % 3
        if variant == 1:
            reps = max(4, min(10, int(round((dist_km - 3.0) / 0.6))))
            rep_m = 400
            rec_s = 75
            title = f"400m Speed Repeats ({reps}x)"
            tgt = rep_p
        elif variant == 2:
            reps = max(3, min(7, int(round((dist_km - 3.5) / 1.0))))
            rep_m = 800
            rec_s = 90
            title = f"800m VO2max Intervals ({reps}x)"
            tgt = int_p
        else:
            reps = max(3, min(6, int(round((dist_km - 3.5) / 1.25))))
            rep_m = 1000
            rec_s = 90
            title = f"1km Cruise Intervals ({reps}x)"
            tgt = int_p if plan_type in {"race_5k", "race_10k"} else thr_p

        wu_m = 2000 if dist_km >= 7.0 else 1500
        cd_m = 1500 if dist_km >= 7.0 else 1000
        steps = [
            _step("warmup", "Easy Warmup", "distance_m", wu_m, "pace", easy_p["fast"], easy_p["slow"], 2),
            {
                "repeat_count": reps,
                "steps": [
                    _step("work", f"{rep_m}m Hard", "distance_m", rep_m, "pace", tgt["fast"], tgt["slow"], 5),
                    _step("recovery", "Walk / Light Jog", "time_s", rec_s, "pace", rec_p["fast"], rec_p["slow"], 1),
                ],
            },
            _step("cooldown", "Easy Cooldown", "distance_m", cd_m, "pace", easy_p["fast"], easy_p["slow"], 2),
        ]
        return {
            "workout_type": "intervals",
            "title": title,
            "subtitle": f"{reps}x {rep_m}m @ {format_pace(tgt['target'], unit)} ({rec_s}s rec)",
            "description": "Controlled fast rhythm from rep 1—aim to hold consistent splits through the final rep.",
            "target_pace_sec_km": tgt["target"],
            "target_pace_fast_sec_km": tgt["fast"],
            "target_pace_slow_sec_km": tgt["slow"],
            "is_quality_session": True,
            "steps": steps,
            "duration_min": max(32, int(round(dist_km * (tgt["target"] / 60.0) + 12))),
        }

    if slot_kind == "tempo":
        wu_km = 2.0 if dist_km >= 7.0 else 1.5
        cd_km = 1.5 if dist_km >= 7.0 else 1.0
        work_km = round(max(2.5, dist_km - wu_km - cd_km), 1)
        if phase == "base":
            tgt = hm_p
            label = "Steady Tempo"
        else:
            tgt = thr_p
            label = "Lactate Threshold Tempo"

        if work_km >= 6.0 and week_num % 2 == 0:
            block_m = int(round((work_km / 2.0) * 1000))
            steps = [
                _step("warmup", "Easy Warmup", "distance_m", int(wu_km * 1000), "pace", easy_p["fast"], easy_p["slow"], 2),
                {
                    "repeat_count": 2,
                    "steps": [
                        _step("tempo", "Threshold Block", "distance_m", block_m, "pace", tgt["fast"], tgt["slow"], 4),
                        _step("recovery", "Float Recovery", "time_s", 120, "pace", rec_p["fast"], rec_p["slow"], 2),
                    ],
                },
                _step("cooldown", "Easy Cooldown", "distance_m", int(cd_km * 1000), "pace", easy_p["fast"], easy_p["slow"], 2),
            ]
            sub = f"2x {block_m / 1000:.1f}km @ {format_pace(tgt['target'], unit)}"
        else:
            steps = [
                _step("warmup", "Easy Warmup", "distance_m", int(wu_km * 1000), "pace", easy_p["fast"], easy_p["slow"], 2),
                _step("tempo", label, "distance_m", int(work_km * 1000), "pace", tgt["fast"], tgt["slow"], 4),
                _step("cooldown", "Easy Cooldown", "distance_m", int(cd_km * 1000), "pace", easy_p["fast"], easy_p["slow"], 2),
            ]
            sub = f"{work_km:.1f}km @ {format_pace(tgt['target'], unit)}"

        return {
            "workout_type": "tempo",
            "title": label,
            "subtitle": sub,
            "description": "Comfortably hard—you could speak 2-3 words at a time. Avoid surging early.",
            "target_pace_sec_km": tgt["target"],
            "target_pace_fast_sec_km": tgt["fast"],
            "target_pace_slow_sec_km": tgt["slow"],
            "is_quality_session": True,
            "steps": steps,
            "duration_min": max(30, int(round(dist_km * (tgt["target"] / 60.0) + 6))),
        }

    if slot_kind == "long":
        if phase in {"build", "peak"} and dist_km >= 12.0 and week_num % 2 == 0:
            easy_part_m = int(round((dist_km * 0.65) * 1000))
            fast_part_m = int(round(dist_km * 1000)) - easy_part_m
            fin_tgt = mara_p if plan_type == "race_marathon" else hm_p
            w_type = "long_race_pace" if plan_type in {"race_half", "race_marathon"} else "long_progressive"
            title = "Race-Pace Finish Long Run" if w_type == "long_race_pace" else "Progressive Long Run"
            steps = [
                _step("steady", "Relaxed Aerobic Opening", "distance_m", easy_part_m, "pace", easy_p["fast"], easy_p["slow"], 2),
                _step("tempo", "Controlled Strong Finish", "distance_m", fast_part_m, "pace", fin_tgt["fast"], fin_tgt["slow"], 3),
            ]
            return {
                "workout_type": w_type,
                "title": title,
                "subtitle": f"{easy_part_m / 1000:.1f}km easy + {fast_part_m / 1000:.1f}km @ {format_pace(fin_tgt['target'], unit)}",
                "description": "Practice fuelling and lock smoothly into goal rhythm on tired legs in the closing third.",
                "target_pace_sec_km": fin_tgt["target"],
                "target_pace_fast_sec_km": fin_tgt["fast"],
                "target_pace_slow_sec_km": easy_p["slow"],
                "is_quality_session": True,
                "steps": steps,
                "duration_min": max(45, int(round(dist_km * (easy_p["target"] / 60.0)))),
            }

        steps = [_step("steady", "Long Aerobic Run", "distance_m", int(round(dist_km * 1000)), "pace", easy_p["fast"], easy_p["slow"], 2)]
        return {
            "workout_type": "long_easy",
            "title": "Conversational Long Run",
            "subtitle": f"{dist_km:.1f}km steady @ {format_pace(easy_p['target'], unit)}",
            "description": "Time on feet builds mitochondrial density and tendon resilience. Keep effort controlled.",
            "target_pace_sec_km": easy_p["target"],
            "target_pace_fast_sec_km": easy_p["fast"],
            "target_pace_slow_sec_km": easy_p["slow"],
            "is_quality_session": False,
            "steps": steps,
            "duration_min": max(40, int(round(dist_km * (easy_p["target"] / 60.0)))),
        }

    if slot_kind == "race":
        race_m = PLAN_TYPE_SPECS[plan_type]["distance_m"]
        race_km = round(race_m / 1000.0, 2)
        if goal_race_pace_s and goal_race_pace_s > 120:
            tgt_p = {"fast": max(120, goal_race_pace_s - 4), "target": goal_race_pace_s, "slow": goal_race_pace_s + 5}
        elif plan_type == "race_5k":
            tgt_p = int_p
        elif plan_type == "race_10k":
            tgt_p = thr_p
        elif plan_type in {"race_10m", "race_half"}:
            tgt_p = hm_p
        elif plan_type == "race_marathon":
            tgt_p = mara_p
        else:
            tgt_p = thr_p
        steps = [
            _step("warmup", "Light Jog & Strides", "time_s", 600, "pace", easy_p["fast"], easy_p["slow"], 2),
            _step("work", f"{PLAN_TYPE_SPECS[plan_type]['label']} Goal Race", "distance_m", race_m, "pace", tgt_p["fast"], tgt_p["slow"], 4),
        ]
        return {
            "workout_type": "race_a",
            "title": f"Race Day: {PLAN_TYPE_SPECS[plan_type]['label']}",
            "subtitle": f"{race_km:.1f}km @ goal {format_pace(tgt_p['target'], unit)}",
            "description": "Trust your training. Controlled first 20%, lock into rhythm mid-race, empty the tank late.",
            "target_pace_sec_km": tgt_p["target"],
            "target_pace_fast_sec_km": tgt_p["fast"],
            "target_pace_slow_sec_km": tgt_p["slow"],
            "is_quality_session": True,
            "steps": steps,
            "duration_min": max(25, int(round((race_km * tgt_p["target"]) / 60.0))),
        }

    # Easy or Easy + Strides
    with_strides = slot_kind == "easy_strides" and phase != "taper"
    steps = [_step("easy", "Easy Aerobic Run", "distance_m", int(round(dist_km * 1000)), "pace", easy_p["fast"], easy_p["slow"], 2)]
    if with_strides:
        steps.append(
            {
                "repeat_count": 4,
                "steps": [
                    _step("strides", "Fast Relaxed Stride", "time_s", 20, "pace", rep_p["fast"], rep_p["slow"], 4),
                    _step("recovery", "Walk / Easy Jog", "time_s", 45, "open", None, None, 1),
                ],
            }
        )
    return {
        "workout_type": "easy_strides" if with_strides else "easy",
        "title": "Easy Run + Strides" if with_strides else "Easy Aerobic Run",
        "subtitle": f"{dist_km:.1f}km @ {format_pace(easy_p['target'], unit)}" + (" + 4x 20s strides" if with_strides else ""),
        "description": "Truly conversational pace—let your heart rate settle in Zone 2.",
        "target_pace_sec_km": easy_p["target"],
        "target_pace_fast_sec_km": easy_p["fast"],
        "target_pace_slow_sec_km": easy_p["slow"],
        "is_quality_session": False,
        "steps": steps,
        "duration_min": max(20, int(round(dist_km * (easy_p["target"] / 60.0)))),
    }


def _assign_day_slots(run_days: list[int], long_day: int, plan_type: str, phase: str) -> list[tuple[int, str, float]]:
    """Map running weekdays to (weekday, slot_kind, volume_share)."""
    n = len(run_days)
    if phase == "race" and plan_type != "couch_to_5k":
        slots: list[tuple[int, str, float]] = []
        others = [d for d in run_days if d != long_day]
        for idx, d in enumerate(others):
            slots.append((d, "easy_strides" if idx == len(others) - 1 else "easy", 0.35 / max(1, len(others))))
        slots.append((long_day, "race", 0.65))
        return sorted(slots, key=lambda x: x[0])

    if plan_type in {"couch_to_5k", "return_to_running"}:
        share = round(1.0 / n, 3)
        return [(d, "run_walk" if plan_type == "couch_to_5k" else "easy", share) for d in run_days]

    others = [d for d in run_days if d != long_day]
    long_share = 0.36 if n >= 4 else 0.42
    if phase == "taper":
        long_share = 0.34

    slots = [(long_day, "long", long_share)]
    rem_share = 1.0 - long_share
    if not others:
        return slots

    # Pick non-adjacent quality days
    quality_kinds: list[str] = []
    if plan_type == "maintenance":
        quality_kinds = ["tempo"] if n >= 3 else []
    elif plan_type == "base_build":
        quality_kinds = ["tempo", "easy_strides"] if n >= 4 else ["easy_strides"]
    elif phase in {"deload", "taper"}:
        quality_kinds = ["tempo"]
    elif n >= 4:
        quality_kinds = ["intervals", "tempo"]
    elif n == 3:
        quality_kinds = ["intervals" if phase == "peak" else "tempo"]

    assigned: dict[int, str] = {}
    for q_kind in quality_kinds:
        # Prefer day at least 2 days away from long_day and any already-assigned quality day
        candidates = sorted(
            [d for d in others if d not in assigned],
            key=lambda d: min(abs(d - q) for q in [long_day, *assigned.keys()]),
            reverse=True,
        )
        if candidates:
            assigned[candidates[0]] = q_kind

    easy_count = 0
    for d in others:
        if d not in assigned:
            assigned[d] = "easy_strides" if easy_count == 0 and n >= 3 else "easy"
            easy_count += 1

    per_other = rem_share / len(others)
    for d in others:
        slots.append((d, assigned[d], per_other))

    return sorted(slots, key=lambda x: x[0])


def build_workouts_for_week(
    plan: TrainingPlan,
    week: PlanWeek,
    num_weeks: int,
    paces: dict[str, dict[str, int]],
    unit_system: str,
    equipment_mode: str = "dumbbells",
) -> list[PlannedWorkout]:
    """Build PlannedWorkout ORM objects for a single PlanWeek."""
    avail = json.loads(plan.available_weekdays_json or "[0,1,3,5,6]")
    run_days = _pick_run_weekdays(avail, plan.days_per_week, plan.long_run_weekday)
    slots = _assign_day_slots(run_days, plan.long_run_weekday, plan.plan_type, week.phase)
    week_start = date.fromisoformat(week.start_date)
    now_iso = utc_now_iso()

    goal_race_pace_s = None
    if plan.target_time_s and plan.target_distance_m > 0:
        goal_v = vdot_from_performance(plan.target_distance_m, plan.target_time_s)
        if goal_v - float(plan.current_vdot) <= 4.5:
            goal_race_pace_s = int(round(plan.target_time_s / (plan.target_distance_m / 1000.0)))

    workouts: list[PlannedWorkout] = []
    for weekday, slot_kind, share in slots:
        w_date = (week_start + timedelta(days=weekday)).isoformat()
        if slot_kind == "race":
            dist_km = round(plan.target_distance_m / 1000.0, 2)
        else:
            dist_km = round(max(2.5, week.target_volume_km * share), 1)
        spec = _build_quality_workout(
            slot_kind=slot_kind,
            week_num=week.week_number,
            num_weeks=num_weeks,
            phase=week.phase,
            dist_km=dist_km,
            paces=paces,
            plan_type=plan.plan_type,
            terrain=plan.terrain,
            unit=unit_system,
            goal_race_pace_s=goal_race_pace_s,
        )
        workouts.append(
            PlannedWorkout(
                id=new_id("wo"),
                plan_id=plan.id,
                week_id=week.id,
                scheduled_date=w_date,
                category="race" if slot_kind == "race" else "run",
                workout_type=spec["workout_type"],
                title=spec["title"],
                subtitle=spec["subtitle"],
                description=spec["description"],
                planned_distance_km=dist_km,
                planned_duration_min=spec["duration_min"],
                target_pace_sec_km=spec["target_pace_sec_km"],
                target_pace_fast_sec_km=spec["target_pace_fast_sec_km"],
                target_pace_slow_sec_km=spec["target_pace_slow_sec_km"],
                is_quality_session=spec["is_quality_session"],
                steps_json=json.dumps(spec["steps"]),
                status="scheduled",
                updated_at=now_iso,
            )
        )

    # Place optional Strength & Mobility on non-running or non-quality days
    used_quality_dates = {w.scheduled_date for w in workouts if w.is_quality_session or w.category == "race"}
    non_run_days = [d for d in range(7) if d not in run_days]
    if plan.include_strength and week.phase != "race":
        strength_day = next((d for d in non_run_days if (week_start + timedelta(days=d)).isoformat() not in used_quality_dates), None)
        if strength_day is None:
            strength_day = next((d for d, s, _ in slots if s in {"easy", "easy_strides"}), run_days[0])
        s_date = (week_start + timedelta(days=strength_day)).isoformat()
        s_spec = build_strength_or_mobility_spec("strength", week.week_number, week.phase, equipment_mode)
        workouts.append(
            PlannedWorkout(
                id=new_id("wo"),
                plan_id=plan.id,
                week_id=week.id,
                scheduled_date=s_date,
                category="strength",
                workout_type="strength",
                title=s_spec["title"],
                subtitle=s_spec["subtitle"],
                description=s_spec["description"],
                planned_distance_km=0.0,
                planned_duration_min=s_spec["duration_min"],
                is_quality_session=False,
                steps_json=json.dumps(s_spec["exercises"]),
                status="scheduled",
                updated_at=now_iso,
            )
        )

    if plan.include_mobility:
        mob_day = next(
            (d for d in reversed(non_run_days) if d != (strength_day if plan.include_strength and week.phase != "race" else -1)),
            plan.long_run_weekday,
        )
        m_date = (week_start + timedelta(days=mob_day)).isoformat()
        m_spec = build_strength_or_mobility_spec("mobility", week.week_number, week.phase, equipment_mode)
        workouts.append(
            PlannedWorkout(
                id=new_id("wo"),
                plan_id=plan.id,
                week_id=week.id,
                scheduled_date=m_date,
                category="mobility",
                workout_type="mobility",
                title=m_spec["title"],
                subtitle=m_spec["subtitle"],
                description=m_spec["description"],
                planned_distance_km=0.0,
                planned_duration_min=m_spec["duration_min"],
                is_quality_session=False,
                steps_json=json.dumps(m_spec["exercises"]),
                status="scheduled",
                updated_at=now_iso,
            )
        )

    return workouts


def generate_plan_bundle(
    profile: AthleteProfile,
    *,
    name: str | None = None,
    plan_type: str = "race_10k",
    start_date_str: str | None = None,
    race_date_str: str | None = None,
    weeks: int | None = None,
    benchmark_distance_m: int | None = None,
    benchmark_time_s: int | None = None,
    vdot_override: float | None = None,
    target_time_s: int | None = None,
    days_per_week: int = 4,
    available_weekdays: list[int] | None = None,
    long_run_weekday: int = 6,
    difficulty: str = "balanced",
    volume_progression: str = "steady",
    starting_weekly_km: float | None = None,
    terrain: str = "flat",
    include_strength: bool = True,
    include_mobility: bool = True,
) -> tuple[TrainingPlan, list[PlanWeek], list[PlannedWorkout]]:
    """Construct a complete periodised TrainingPlan, PlanWeeks, and PlannedWorkouts."""
    spec = PLAN_TYPE_SPECS.get(plan_type, PLAN_TYPE_SPECS["race_10k"])
    today = date.today()
    start_d = date.fromisoformat(start_date_str) if start_date_str else today
    # Align plan weeks cleanly to Monday of start_d's week
    monday_start = start_d - timedelta(days=start_d.weekday())

    if race_date_str:
        race_d = date.fromisoformat(race_date_str)
        raw_weeks = max(spec["min_weeks"], min(spec["max_weeks"], ((race_d - monday_start).days // 7) + 1))
    else:
        raw_weeks = max(spec["min_weeks"], min(spec["max_weeks"], weeks or spec["default_weeks"]))
        race_d = monday_start + timedelta(days=(raw_weeks - 1) * 7 + long_run_weekday)

    if benchmark_distance_m and benchmark_time_s:
        vdot = vdot_from_performance(benchmark_distance_m, benchmark_time_s)
    elif vdot_override:
        vdot = round(float(vdot_override), 2)
    else:
        vdot = round(float(profile.current_vdot or 42.0), 2)

    start_km = float(starting_weekly_km or spec["default_start_km"])
    avail = available_weekdays or [0, 1, 3, 5, 6]
    week_specs = _assign_phases_and_volumes(plan_type, raw_weeks, start_km, difficulty, volume_progression)
    peak_km = max(vol for _, vol, _ in week_specs)
    pred_race_s = predict_race_time(vdot, spec["distance_m"])

    now_iso = utc_now_iso()
    plan = TrainingPlan(
        id=new_id("plan"),
        name=name or spec["label"],
        plan_type=plan_type,
        status="active",
        start_date=monday_start.isoformat(),
        end_date=(monday_start + timedelta(days=raw_weeks * 7 - 1)).isoformat(),
        race_date=race_d.isoformat() if plan_type.startswith("race_") or plan_type == "couch_to_5k" else None,
        target_distance_m=spec["distance_m"],
        target_time_s=target_time_s or pred_race_s,
        baseline_vdot=vdot,
        current_vdot=vdot,
        predicted_race_time_s=pred_race_s,
        days_per_week=days_per_week,
        available_weekdays_json=json.dumps(sorted({d % 7 for d in avail})),
        long_run_weekday=long_run_weekday % 7,
        difficulty=difficulty,
        volume_progression=volume_progression,
        starting_weekly_km=round(start_km, 1),
        peak_weekly_km=round(peak_km, 1),
        terrain=terrain,
        include_strength=include_strength,
        include_mobility=include_mobility,
        created_at=now_iso,
        updated_at=now_iso,
    )

    goal_vdot = (
        vdot_from_performance(plan.target_distance_m, plan.target_time_s)
        if plan.target_time_s
        else vdot
    )
    week_objs: list[PlanWeek] = []
    workout_objs: list[PlannedWorkout] = []

    for idx, (phase, vol_km, is_deload) in enumerate(week_specs):
        wk_num = idx + 1
        wk_start = monday_start + timedelta(days=idx * 7)
        wk_end = wk_start + timedelta(days=6)
        wk = PlanWeek(
            id=new_id("wk"),
            plan_id=plan.id,
            week_number=wk_num,
            start_date=wk_start.isoformat(),
            end_date=wk_end.isoformat(),
            phase=phase,
            target_volume_km=vol_km,
            is_deload=is_deload,
            notes=f"{phase.title()} phase · Target {vol_km:.1f} km",
        )
        week_objs.append(wk)
        eff_vdot = week_effective_vdot(vdot, goal_vdot, wk_num, raw_weeks)
        wk_paces = training_paces(eff_vdot)
        wk_workouts = build_workouts_for_week(
            plan,
            wk,
            raw_weeks,
            wk_paces,
            profile.unit_system,
            getattr(profile, "strength_equipment", "dumbbells"),
        )
        # Do not schedule workouts strictly prior to requested start_d
        for wo in wk_workouts:
            if wo.scheduled_date >= start_d.isoformat():
                workout_objs.append(wo)

    return plan, week_objs, workout_objs


def repace_future_workouts(
    db: Session,
    plan: TrainingPlan,
    new_vdot: float,
    profile: AthleteProfile,
) -> list[PlannedWorkout]:
    """Recalculate target paces & steps_json on all future scheduled running workouts."""
    today_iso = date.today().isoformat()
    plan.current_vdot = round(new_vdot, 2)
    plan.predicted_race_time_s = predict_race_time(new_vdot, plan.target_distance_m)
    plan.updated_at = utc_now_iso()
    profile.current_vdot = round(new_vdot, 2)
    profile.updated_at = utc_now_iso()

    all_weeks = db.query(PlanWeek).filter(PlanWeek.plan_id == plan.id).all()
    total_weeks = max(1, len(all_weeks))
    week_num_by_id = {w.id: w.week_number for w in all_weeks}
    goal_vdot = (
        vdot_from_performance(plan.target_distance_m, plan.target_time_s)
        if plan.target_time_s
        else new_vdot
    )

    future_workouts = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.status == "scheduled",
            PlannedWorkout.scheduled_date >= today_iso,
            PlannedWorkout.category.in_(["run", "race"]),
        )
        .all()
    )

    updated: list[PlannedWorkout] = []
    for wo in future_workouts:
        wk_num = week_num_by_id.get(wo.week_id, 1)
        eff_vdot = week_effective_vdot(new_vdot, goal_vdot, wk_num, total_weeks)
        paces = training_paces(eff_vdot)
        zone_map = {
            "easy": paces["easy"],
            "easy_strides": paces["easy"],
            "long_easy": paces["easy"],
            "run_walk": paces["easy"],
            "recovery": paces["recovery"],
            "tempo": paces["threshold"],
            "intervals": paces["interval"],
            "hills": paces["interval"],
            "long_progressive": paces["half_marathon"],
            "long_race_pace": paces["marathon"] if plan.plan_type == "race_marathon" else paces["half_marathon"],
            "race_a": paces["threshold"] if plan.plan_type == "race_10k" else (paces["interval"] if plan.plan_type == "race_5k" else paces["half_marathon"]),
            "race_b": paces["threshold"],
        }
        main_zone = zone_map.get(wo.workout_type, paces["easy"])
        wo.target_pace_sec_km = main_zone["target"]
        wo.target_pace_fast_sec_km = main_zone["fast"]
        wo.target_pace_slow_sec_km = main_zone["slow"]

        try:
            steps = json.loads(wo.steps_json or "[]")
        except json.JSONDecodeError:
            steps = []

        def _update_step(st: dict[str, Any]) -> None:
            if st.get("repeat_count") and isinstance(st.get("steps"), list):
                for sub in st["steps"]:
                    _update_step(sub)
                return
            kind = st.get("kind", "steady")
            if kind in {"easy", "warmup", "cooldown", "steady", "run_walk"}:
                z = paces["easy"]
            elif kind == "recovery":
                z = paces["recovery"]
            elif kind == "strides":
                z = paces["repetition"]
            elif kind == "tempo":
                z = main_zone if wo.workout_type in {"tempo", "long_progressive", "long_race_pace"} else paces["threshold"]
            elif kind in {"work", "hills"}:
                z = main_zone
            else:
                z = main_zone
            if st.get("target_type") == "pace":
                st["target_pace_fast_sec_km"] = z["fast"]
                st["target_pace_slow_sec_km"] = z["slow"]

        for st in steps:
            _update_step(st)

        wo.steps_json = json.dumps(steps)
        if wo.workout_type in {"tempo", "easy", "easy_strides", "long_easy"}:
            wo.subtitle = f"{wo.planned_distance_km:.1f}km @ {format_pace(main_zone['target'], profile.unit_system)}"
        wo.updated_at = utc_now_iso()
        updated.append(wo)

    db.flush()
    return updated

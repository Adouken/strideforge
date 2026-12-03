"""Live plan adjustments: workout rescheduling, mid-plan reconfigure, life events & missed-run handling."""

from __future__ import annotations

from datetime import date, timedelta
import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import AthleteProfile, PlanLifeEvent, PlanWeek, PlannedWorkout, TrainingPlan, new_id, utc_now_iso
from .plan_generator import PLAN_TYPE_SPECS, build_workouts_for_week, week_effective_vdot
from .vdot import format_pace, predict_race_time, training_paces, vdot_from_performance


def _conflict_categories(category: str) -> set[str]:
    """Return workout categories that cannot normally coexist on one day."""
    return {"run", "race"} if category in {"run", "race"} else {category}


def _fmt_short_date(iso_date: str) -> str:
    d = date.fromisoformat(iso_date)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"


def _plan_week_for_date(db: Session, plan_id: str, iso_date: str) -> PlanWeek | None:
    return (
        db.query(PlanWeek)
        .filter(
            PlanWeek.plan_id == plan_id,
            PlanWeek.start_date <= iso_date,
            PlanWeek.end_date >= iso_date,
        )
        .first()
    )


def _week_bounds(db: Session, plan_id: str, ref_iso: str) -> tuple[date, date, PlanWeek | None]:
    wk = _plan_week_for_date(db, plan_id, ref_iso)
    if wk is not None:
        return date.fromisoformat(wk.start_date), date.fromisoformat(wk.end_date), wk
    ref_d = date.fromisoformat(ref_iso)
    monday = ref_d - timedelta(days=ref_d.weekday())
    return monday, monday + timedelta(days=6), None


def _recompute_weeks_target_volume(db: Session, week_ids: set[str]) -> None:
    """Keep PlanWeek.target_volume_km aligned after cross-week moves or dropped runs."""
    for week_id in week_ids:
        if not week_id:
            continue
        wk = db.get(PlanWeek, week_id)
        if wk is None:
            continue
        runs = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.week_id == week_id,
                PlannedWorkout.category.in_(["run", "race"]),
                PlannedWorkout.status.in_(["scheduled", "completed"]),
            )
            .all()
        )
        wk.target_volume_km = round(sum(float(w.planned_distance_km or 0.0) for w in runs), 1)


def _brief_workout(wo: PlannedWorkout) -> dict[str, Any]:
    return {
        "id": wo.id,
        "title": wo.title,
        "subtitle": wo.subtitle,
        "scheduled_date": wo.scheduled_date,
        "category": wo.category,
        "workout_type": wo.workout_type,
        "planned_distance_km": wo.planned_distance_km,
        "planned_duration_min": wo.planned_duration_min,
        "is_quality_session": wo.is_quality_session,
        "status": wo.status,
    }


def _move_entry(wo: PlannedWorkout, to_date: str | None, action: str) -> dict[str, Any]:
    return {
        "workout_id": wo.id,
        "title": wo.title,
        "category": wo.category,
        "workout_type": wo.workout_type,
        "planned_distance_km": wo.planned_distance_km,
        "is_quality_session": wo.is_quality_session,
        "from_date": wo.scheduled_date,
        "to_date": to_date,
        "action": action,
    }


def _simulate_quality_warnings(
    all_workouts: list[PlannedWorkout],
    overrides: dict[str, str],
    dropped_ids: set[str],
    check_ids: set[str],
) -> list[str]:
    active_quality = [
        w
        for w in all_workouts
        if w.is_quality_session
        and w.id not in dropped_ids
        and (w.status in {"scheduled", "completed"} or w.id in overrides)
    ]
    warnings: list[str] = []
    seen: set[str] = set()
    for w in active_quality:
        if w.id not in check_ids:
            continue
        d1 = date.fromisoformat(overrides.get(w.id, w.scheduled_date))
        for other in active_quality:
            if other.id == w.id:
                continue
            other_date_str = overrides.get(other.id, other.scheduled_date)
            d2 = date.fromisoformat(other_date_str)
            if abs((d1 - d2).days) <= 1:
                msg = f"Back-to-back intensity warning: '{other.title}' is on {other_date_str}."
                if msg not in seen:
                    seen.add(msg)
                    warnings.append(msg)
    return warnings


def _quality_violation_count(
    all_workouts: list[PlannedWorkout],
    overrides: dict[str, str],
    dropped_ids: set[str],
) -> int:
    active_quality = [
        (w, date.fromisoformat(overrides.get(w.id, w.scheduled_date)))
        for w in all_workouts
        if w.is_quality_session
        and w.id not in dropped_ids
        and (w.status in {"scheduled", "completed"} or w.id in overrides)
    ]
    score = 0
    for idx, (_w1, d1) in enumerate(active_quality):
        for _w2, d2 in active_quality[idx + 1 :]:
            gap = abs((d1 - d2).days)
            if gap == 0:
                score += 10
            elif gap == 1:
                score += 1
    return score


def _build_reschedule_summary(old_date: str, moves: list[dict[str, Any]], busy_day_kept_free: bool) -> str:
    if not moves:
        return "No schedule changes required."
    parts: list[str] = []
    for mv in moves:
        act = mv["action"]
        if act == "drop_easy":
            parts.append(f"drop {mv['title']}")
        elif act == "cascade":
            parts.append(f"{mv['title']} shifts to {_fmt_short_date(mv['to_date'])}")
        elif act == "swap":
            parts.append(f"{mv['title']} swaps to {_fmt_short_date(mv['to_date'])}")
        elif act == "companion_move":
            parts.append(f"{mv['title']} → {_fmt_short_date(mv['to_date'])}")
        else:
            parts.append(f"{mv['title']} → {_fmt_short_date(mv['to_date'])}")
    prefix = f"{_fmt_short_date(old_date)} stays free · " if busy_day_kept_free else ""
    return prefix + ", ".join(parts)


def check_hard_day_adjacency(db: Session, plan_id: str, target_date: str, exclude_ids: set[str]) -> list[str]:
    """Warn if scheduling a quality run adjacent (<=1 day) to another quality run."""
    td = date.fromisoformat(target_date)
    adj_dates = {(td - timedelta(days=1)).isoformat(), td.isoformat(), (td + timedelta(days=1)).isoformat()}
    neighbors = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan_id,
            PlannedWorkout.scheduled_date.in_(adj_dates),
            PlannedWorkout.is_quality_session == True,  # noqa: E712
            PlannedWorkout.status.in_(["scheduled", "completed"]),
        )
        .all()
    )
    warnings = []
    for n in neighbors:
        if n.id not in exclude_ids:
            warnings.append(f"Back-to-back intensity warning: '{n.title}' is on {n.scheduled_date}.")
    return warnings


def plan_reschedule(
    db: Session,
    workout: PlannedWorkout,
    target_date: str | None = None,
    mode: str = "smart_busy",
    full_week_action: str = "ask",
    include_companion_sessions: bool = False,
    allow_next_week: bool = True,
) -> dict[str, Any]:
    """Compute a read-only reschedule plan (moves, cascades, warnings, or conflict resolution)."""
    old_date = workout.scheduled_date
    old_d = date.fromisoformat(old_date)
    today_iso = date.today().isoformat()
    conflict_cats = _conflict_categories(workout.category)

    plan = db.get(TrainingPlan, workout.plan_id)
    preferred_weekdays = set(json.loads(plan.available_weekdays_json or "[]")) if plan else set()

    src_start, src_end, _ = _week_bounds(db, workout.plan_id, old_date)
    next_start, next_end, _ = _week_bounds(db, workout.plan_id, (src_end + timedelta(days=1)).isoformat())

    if mode == "auto_shuffle":
        min_cand_iso = max(src_start.isoformat(), today_iso) if old_date >= today_iso else src_start.isoformat()
        candidate_dates: list[str] = []
        cur = src_start
        while cur <= src_end:
            c_iso = cur.isoformat()
            if c_iso != old_date and c_iso >= min_cand_iso:
                candidate_dates.append(c_iso)
            cur += timedelta(days=1)
        if allow_next_week:
            for offset in range(3):
                c_iso = (next_start + timedelta(days=offset)).isoformat()
                if c_iso != old_date and c_iso >= min_cand_iso:
                    candidate_dates.append(c_iso)
        if not candidate_dates:
            candidate_dates.append((old_d + timedelta(days=1)).isoformat())

        scored: list[tuple[tuple[int, ...], dict[str, Any]]] = []
        window_workouts = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == workout.plan_id,
                PlannedWorkout.scheduled_date >= (src_start - timedelta(days=2)).isoformat(),
                PlannedWorkout.scheduled_date <= (next_end + timedelta(days=2)).isoformat(),
            )
            .all()
        )
        for cand_iso in candidate_dates:
            res = plan_reschedule(
                db,
                workout,
                target_date=cand_iso,
                mode="smart_busy",
                full_week_action=full_week_action,
                include_companion_sessions=include_companion_sessions,
                allow_next_week=False,
            )
            cand_d = date.fromisoformat(cand_iso)
            overrides = {
                mv["workout_id"]: mv["to_date"]
                for mv in res["moves"]
                if mv.get("to_date") is not None
            }
            dropped = {mv["workout_id"] for mv in res["moves"] if mv["action"] == "drop_easy"}
            q_score = _quality_violation_count(window_workouts, overrides, dropped)
            run_moves = [mv for mv in res["moves"] if mv["action"] != "companion_move"]
            has_stack_warn = 1 if any("stacked" in w.lower() for w in res["warnings"]) else 0
            key = (
                1 if res["requires_resolution"] else 0,
                has_stack_warn,
                q_score,
                1 if res["crosses_week"] else 0,
                max(0, len(run_moves) - 1),
                0 if cand_d.weekday() in preferred_weekdays else 1,
                abs((cand_d - old_d).days),
            )
            scored.append((key, res))

        scored.sort(key=lambda item: item[0])
        best = dict(scored[0][1])
        best["mode"] = "auto_shuffle"
        return best

    if not target_date:
        raise ValueError("target_date is required unless mode='auto_shuffle'")

    target_d = date.fromisoformat(target_date)
    dest_start, dest_end, _ = _week_bounds(db, workout.plan_id, target_date)
    crosses_week = dest_start != src_start

    win_min = (min(src_start, dest_start, target_d, old_d) - timedelta(days=2)).isoformat()
    win_max = (max(src_end, dest_end, next_end, target_d, old_d) + timedelta(days=2)).isoformat()
    all_workouts = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == workout.plan_id,
            PlannedWorkout.scheduled_date >= win_min,
            PlannedWorkout.scheduled_date <= win_max,
        )
        .all()
    )

    if target_date == old_date:
        same_day_warnings = (
            _simulate_quality_warnings(all_workouts, {}, set(), {workout.id})
            if workout.is_quality_session
            else []
        )
        return {
            "mode": mode,
            "target_date": target_date,
            "from_date": old_date,
            "busy_day_kept_free": False,
            "crosses_week": False,
            "moves": [],
            "warnings": same_day_warnings,
            "requires_resolution": False,
            "resolution_options": [],
            "candidate_drop_workout": None,
            "summary": "Already scheduled on this date.",
        }

    blockers = [
        w
        for w in all_workouts
        if w.id != workout.id
        and w.scheduled_date == target_date
        and w.category in conflict_cats
        and w.status in {"scheduled", "completed"}
    ]
    blocker = next(
        (w for w in blockers if w.status == "completed" or w.workout_type == "race_a"),
        blockers[0] if blockers else None,
    )

    moves: list[dict[str, Any]] = []
    warnings: list[str] = []
    requires_resolution = False
    resolution_options: list[str] = []
    candidate_drop_dict: dict[str, Any] | None = None
    resolution_summary: str | None = None

    if mode == "swap":
        moves.append(_move_entry(workout, target_date, "move"))
        if blocker is not None:
            if blocker.status == "completed" or blocker.workout_type == "race_a":
                warnings.append(
                    f"Cannot swap with locked session '{blocker.title}' on {target_date}; runs will stack."
                )
            else:
                moves.append(_move_entry(blocker, old_date, "swap"))

    elif mode == "stack":
        moves.append(_move_entry(workout, target_date, "move"))
        if blocker is not None:
            warnings.append(f"Two sessions stacked on {target_date} alongside '{blocker.title}'.")

    else:  # smart_busy
        if blocker is None:
            moves.append(_move_entry(workout, target_date, "move"))
        elif blocker.status == "completed" or blocker.workout_type == "race_a":
            if full_week_action == "stack":
                moves.append(_move_entry(workout, target_date, "move"))
                warnings.append(f"Two sessions stacked on {target_date} alongside '{blocker.title}'.")
            else:
                requires_resolution = True
                resolution_options = ["stack"]
                resolution_summary = f"'{blocker.title}' on {_fmt_short_date(target_date)} cannot be moved — confirm stacking both sessions if needed."
        else:
            occupied = {
                w.scheduled_date
                for w in all_workouts
                if w.id not in {workout.id, blocker.id}
                and w.category in conflict_cats
                and w.status in {"scheduled", "completed"}
            }
            min_cascade_iso = today_iso if blocker.scheduled_date >= today_iso else dest_start.isoformat()
            blocker_d = date.fromisoformat(blocker.scheduled_date)
            open_days: list[date] = []
            cur = dest_start
            while cur <= dest_end:
                c_iso = cur.isoformat()
                if c_iso not in {old_date, target_date} and c_iso >= min_cascade_iso and c_iso not in occupied:
                    open_days.append(cur)
                cur += timedelta(days=1)

            if open_days:
                best_day: date | None = None
                best_key: tuple[int, int, int] | None = None
                for cand in open_days:
                    cand_iso = cand.isoformat()
                    test_overrides = {workout.id: target_date, blocker.id: cand_iso}
                    q_viol = _quality_violation_count(all_workouts, test_overrides, set())
                    key = (
                        q_viol,
                        0 if cand.weekday() in preferred_weekdays else 1,
                        abs((cand - blocker_d).days),
                    )
                    if best_key is None or key < best_key:
                        best_key = key
                        best_day = cand
                assert best_day is not None
                moves.append(_move_entry(workout, target_date, "move"))
                moves.append(_move_entry(blocker, best_day.isoformat(), "cascade"))
            else:
                # No open day left in target week: offer Drop Shortest Easy Run or Stack
                min_drop_iso = today_iso if old_date >= today_iso else dest_start.isoformat()
                candidate_drop: PlannedWorkout | None = None
                if (
                    blocker.category == "run"
                    and not blocker.is_quality_session
                    and blocker.workout_type not in {"race_a", "race_b"}
                ):
                    candidate_drop = blocker
                else:
                    easy_pool = [
                        w
                        for w in all_workouts
                        if w.id != workout.id
                        and w.category == "run"
                        and w.status == "scheduled"
                        and not w.is_quality_session
                        and w.workout_type not in {"race_a", "race_b"}
                        and w.scheduled_date != old_date
                        and dest_start.isoformat() <= w.scheduled_date <= dest_end.isoformat()
                        and w.scheduled_date >= min_drop_iso
                    ]
                    easy_pool.sort(key=lambda w: (float(w.planned_distance_km or 0.0), w.scheduled_date))
                    candidate_drop = easy_pool[0] if easy_pool else None

                if candidate_drop is not None:
                    candidate_drop_dict = _brief_workout(candidate_drop)

                if full_week_action == "ask":
                    requires_resolution = True
                    resolution_options = ["drop_easy", "stack"] if candidate_drop else ["stack"]
                    resolution_summary = (
                        "No free run day left in that week — drop an easy run to keep your busy day clear, or stack both runs."
                    )
                elif full_week_action == "drop_easy" and candidate_drop is not None:
                    moves.append(_move_entry(workout, target_date, "move"))
                    if candidate_drop.id == blocker.id:
                        moves.append(_move_entry(blocker, None, "drop_easy"))
                    else:
                        moves.append(_move_entry(blocker, candidate_drop.scheduled_date, "cascade"))
                        moves.append(_move_entry(candidate_drop, None, "drop_easy"))
                else:
                    moves.append(_move_entry(workout, target_date, "move"))
                    warnings.append(f"Two runs stacked on {target_date} alongside '{blocker.title}'.")

    # Optional companion Strength / Mobility shift off the busy day
    if include_companion_sessions and moves and not requires_resolution and workout.category in {"run", "race"}:
        companions = [
            w
            for w in all_workouts
            if w.id != workout.id
            and w.scheduled_date == old_date
            and w.category in {"strength", "mobility"}
            and w.status == "scheduled"
        ]
        comp_overrides: dict[str, str] = {}
        min_comp_iso = today_iso if old_date >= today_iso else dest_start.isoformat()
        for comp in companions:
            cat_occupied = {
                comp_overrides.get(w.id, w.scheduled_date)
                for w in all_workouts
                if w.id != comp.id and w.category == comp.category and w.status in {"scheduled", "completed"}
            }
            if target_date not in cat_occupied and target_date >= min_comp_iso:
                chosen_iso = target_date
            else:
                comp_candidates: list[date] = []
                for span_start, span_end in ((dest_start, dest_end), (src_start, src_end)):
                    c = span_start
                    while c <= span_end:
                        c_iso = c.isoformat()
                        if c_iso != old_date and c_iso >= min_comp_iso and c_iso not in cat_occupied:
                            comp_candidates.append(c)
                        c += timedelta(days=1)
                if comp_candidates:
                    comp_candidates.sort(key=lambda d_obj: abs((d_obj - target_d).days))
                    chosen_iso = comp_candidates[0].isoformat()
                else:
                    chosen_iso = target_date
            comp_overrides[comp.id] = chosen_iso
            moves.append(_move_entry(comp, chosen_iso, "companion_move"))

    overrides = {mv["workout_id"]: mv["to_date"] for mv in moves if mv.get("to_date") is not None}
    dropped_ids = {mv["workout_id"] for mv in moves if mv["action"] == "drop_easy"}
    check_ids = {mv["workout_id"] for mv in moves if mv["action"] in {"move", "cascade", "swap"}}

    if not requires_resolution:
        warnings.extend(_simulate_quality_warnings(all_workouts, overrides, dropped_ids, check_ids))

    # Deduplicate warnings preserving order
    dedup_warnings: list[str] = []
    for w in warnings:
        if w not in dedup_warnings:
            dedup_warnings.append(w)

    remaining_on_old = [
        w
        for w in all_workouts
        if w.id not in dropped_ids
        and w.category in conflict_cats
        and (w.status in {"scheduled", "completed"} or w.id in overrides)
        and overrides.get(w.id, w.scheduled_date) == old_date
    ]
    busy_day_kept_free = (len(remaining_on_old) == 0) if (moves or requires_resolution) else False

    summary = (
        resolution_summary
        if requires_resolution and resolution_summary
        else _build_reschedule_summary(old_date, moves, busy_day_kept_free and mode != "stack")
    )

    return {
        "mode": mode,
        "target_date": target_date,
        "from_date": old_date,
        "busy_day_kept_free": busy_day_kept_free,
        "crosses_week": crosses_week,
        "moves": moves,
        "warnings": dedup_warnings,
        "requires_resolution": requires_resolution,
        "resolution_options": resolution_options,
        "candidate_drop_workout": candidate_drop_dict,
        "summary": summary,
    }


def apply_reschedule_plan(
    db: Session,
    workout: PlannedWorkout,
    target_date: str | None = None,
    mode: str = "smart_busy",
    full_week_action: str = "ask",
    include_companion_sessions: bool = False,
) -> dict[str, Any]:
    """Execute a planned reschedule atomically, updating weeks and target weekly volumes."""
    plan_res = plan_reschedule(
        db,
        workout,
        target_date=target_date,
        mode=mode,
        full_week_action=full_week_action,
        include_companion_sessions=include_companion_sessions,
    )
    if plan_res["requires_resolution"]:
        return {
            **plan_res,
            "applied": False,
            "moved_workout_id": workout.id,
            "swapped_workout_id": None,
        }

    now_iso = utc_now_iso()
    recompute_week_ids: set[str] = set()
    swapped_id: str | None = None

    for mv in plan_res["moves"]:
        wo = db.get(PlannedWorkout, mv["workout_id"])
        if wo is None:
            continue
        old_week_id = wo.week_id
        if mv["action"] == "drop_easy":
            wo.status = "skipped"
            wo.subtitle = "Dropped to keep busy day free"
            wo.updated_at = now_iso
            if wo.category in {"run", "race"}:
                recompute_week_ids.add(old_week_id)
            continue

        new_date = mv["to_date"]
        assert new_date is not None
        wo.scheduled_date = new_date
        wo.updated_at = now_iso
        if wo.id == workout.id and wo.status in {"skipped", "missed"}:
            wo.status = "scheduled"

        dest_week = _plan_week_for_date(db, wo.plan_id, new_date)
        if dest_week is not None:
            wo.week_id = dest_week.id
        if wo.category in {"run", "race"} and wo.week_id != old_week_id:
            recompute_week_ids.add(old_week_id)
            recompute_week_ids.add(wo.week_id)

        if mv["action"] in {"swap", "cascade"} and swapped_id is None:
            swapped_id = wo.id

    db.flush()
    if recompute_week_ids:
        _recompute_weeks_target_volume(db, recompute_week_ids)
        db.flush()

    return {
        **plan_res,
        "applied": True,
        "moved_workout_id": workout.id,
        "swapped_workout_id": swapped_id,
    }


def _day_status_tag(day_iso: str, current_iso: str, day_workouts: list[PlannedWorkout]) -> tuple[str, bool]:
    active_runs = [
        w
        for w in day_workouts
        if w.category in {"run", "race"} and w.status in {"scheduled", "completed"}
    ]
    has_run = len(active_runs) > 0
    if day_iso == current_iso:
        return "current", has_run
    if active_runs:
        if any(w.status == "completed" for w in active_runs):
            return "completed", True
        if any(w.category == "race" or w.workout_type in {"race_a", "race_b"} for w in active_runs):
            return "race", True
        if any("long" in w.workout_type for w in active_runs):
            return "long", True
        if any(w.is_quality_session for w in active_runs):
            return "quality", True
        return "easy", True
    if any(w.status in {"scheduled", "completed"} for w in day_workouts):
        return "strength_only", False
    return "free", False


def build_reschedule_options(db: Session, workout: PlannedWorkout, profile: AthleteProfile) -> dict[str, Any]:
    """Return this week + next week calendar slots, warnings, companions, and auto-shuffle recommendation."""
    today_iso = date.today().isoformat()
    src_start, src_end, src_wk = _week_bounds(db, workout.plan_id, workout.scheduled_date)
    next_start, next_end, next_wk = _week_bounds(db, workout.plan_id, (src_end + timedelta(days=1)).isoformat())

    plan = db.get(TrainingPlan, workout.plan_id)
    preferred_weekdays = set(json.loads(plan.available_weekdays_json or "[]")) if plan else set()

    span_workouts = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == workout.plan_id,
            PlannedWorkout.scheduled_date >= src_start.isoformat(),
            PlannedWorkout.scheduled_date <= next_end.isoformat(),
        )
        .order_by(PlannedWorkout.scheduled_date.asc(), PlannedWorkout.category.asc())
        .all()
    )
    by_date: dict[str, list[PlannedWorkout]] = {}
    for w in span_workouts:
        by_date.setdefault(w.scheduled_date, []).append(w)

    def build_week_payload(w_start: date, w_end: date, wk: PlanWeek | None) -> dict[str, Any]:
        days_list: list[dict[str, Any]] = []
        cur = w_start
        while cur <= w_end:
            d_iso = cur.isoformat()
            d_wos = by_date.get(d_iso, [])
            status_tag, has_run = _day_status_tag(d_iso, workout.scheduled_date, d_wos)
            is_cur = d_iso == workout.scheduled_date
            smart_warn = False
            smart_cascade = False
            smart_res = False
            if not is_cur:
                dry = plan_reschedule(
                    db,
                    workout,
                    target_date=d_iso,
                    mode="smart_busy",
                    full_week_action="ask",
                    include_companion_sessions=False,
                )
                smart_warn = len(dry["warnings"]) > 0
                smart_cascade = any(mv["action"] == "cascade" for mv in dry["moves"])
                smart_res = bool(dry["requires_resolution"])

            days_list.append(
                {
                    "date": d_iso,
                    "dow": cur.strftime("%a"),
                    "dom": cur.day,
                    "is_today": d_iso == today_iso,
                    "is_past": d_iso < today_iso,
                    "is_current": is_cur,
                    "is_preferred_run_day": cur.weekday() in preferred_weekdays,
                    "status_tag": status_tag,
                    "has_run": has_run,
                    "workouts": [_brief_workout(w) for w in d_wos if w.status != "skipped"],
                    "smart_busy_warning": smart_warn,
                    "smart_busy_needs_cascade": smart_cascade,
                    "smart_busy_requires_resolution": smart_res,
                }
            )
            cur += timedelta(days=1)

        return {
            "week_number": wk.week_number if wk else None,
            "phase": wk.phase if wk else None,
            "target_volume_km": wk.target_volume_km if wk else None,
            "start_date": w_start.isoformat(),
            "end_date": w_end.isoformat(),
            "days": days_list,
        }

    companions = (
        [
            _brief_workout(w)
            for w in by_date.get(workout.scheduled_date, [])
            if w.id != workout.id and w.category in {"strength", "mobility"} and w.status == "scheduled"
        ]
        if workout.category in {"run", "race"}
        else []
    )

    auto_rec = plan_reschedule(
        db,
        workout,
        target_date=None,
        mode="auto_shuffle",
        full_week_action="ask",
        include_companion_sessions=False,
    )

    return {
        "workout": _brief_workout(workout),
        "intervals_auto_sync": bool(profile.intervals_auto_sync and (profile.intervals_api_key or "").strip()),
        "companion_sessions": companions,
        "this_week": build_week_payload(src_start, src_end, src_wk),
        "next_week": build_week_payload(next_start, next_end, next_wk),
        "recommended_auto_shuffle": auto_rec,
    }


def reschedule_workout(
    db: Session,
    workout: PlannedWorkout,
    target_date: str,
    allow_swap: bool = True,
    mode: str | None = None,
    full_week_action: str = "ask",
    include_companion_sessions: bool = False,
) -> dict[str, Any]:
    """Move a workout to `target_date`, supporting smart busy-day cascade, swap, or stack."""
    resolved_mode = mode or ("swap" if allow_swap else "stack")
    return apply_reschedule_plan(
        db,
        workout,
        target_date=target_date,
        mode=resolved_mode,
        full_week_action=full_week_action,
        include_companion_sessions=include_companion_sessions,
    )


def reconfigure_plan(
    db: Session,
    plan: TrainingPlan,
    updates: dict[str, Any],
    profile: AthleteProfile,
) -> TrainingPlan:
    """Update mid-plan preferences while preserving completed history untouched."""
    now_iso = utc_now_iso()
    if updates.get("name"):
        plan.name = updates["name"]
    if updates.get("days_per_week") is not None:
        plan.days_per_week = int(updates["days_per_week"])
    if updates.get("available_weekdays") is not None:
        plan.available_weekdays_json = json.dumps(sorted({int(d) % 7 for d in updates["available_weekdays"]}))
    if updates.get("long_run_weekday") is not None:
        plan.long_run_weekday = int(updates["long_run_weekday"]) % 7
    if updates.get("difficulty") is not None:
        plan.difficulty = updates["difficulty"]
    if updates.get("volume_progression") is not None:
        plan.volume_progression = updates["volume_progression"]
    if updates.get("terrain") is not None:
        plan.terrain = updates["terrain"]
    if updates.get("include_strength") is not None:
        plan.include_strength = bool(updates["include_strength"])
    if updates.get("include_mobility") is not None:
        plan.include_mobility = bool(updates["include_mobility"])
    if updates.get("current_vdot") is not None:
        plan.current_vdot = round(float(updates["current_vdot"]), 2)
        plan.predicted_race_time_s = predict_race_time(plan.current_vdot, plan.target_distance_m)
        profile.current_vdot = plan.current_vdot
        profile.updated_at = now_iso
    if updates.get("target_time_s") is not None:
        plan.target_time_s = int(updates["target_time_s"])
    if updates.get("race_date") is not None:
        plan.race_date = updates["race_date"]

    today_iso = date.today().isoformat()
    all_weeks = db.query(PlanWeek).filter(PlanWeek.plan_id == plan.id).order_by(PlanWeek.week_number).all()
    num_weeks = len(all_weeks)
    goal_vdot = (
        vdot_from_performance(plan.target_distance_m, plan.target_time_s)
        if plan.target_time_s
        else plan.current_vdot
    )

    for wk in all_weeks:
        # Preserve past weeks completely; update current/future weeks' uncompleted sessions
        if wk.end_date < today_iso:
            continue
        future_scheduled = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.week_id == wk.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
            )
            .all()
        )
        for wo in future_scheduled:
            db.delete(wo)
        db.flush()

        eff_vdot = week_effective_vdot(plan.current_vdot, goal_vdot, wk.week_number, num_weeks)
        wk_paces = training_paces(eff_vdot)
        rebuilt = build_workouts_for_week(
            plan,
            wk,
            num_weeks,
            wk_paces,
            profile.unit_system,
            getattr(profile, "strength_equipment", "dumbbells"),
        )
        for wo in rebuilt:
            if wo.scheduled_date >= today_iso:
                db.add(wo)

    plan.updated_at = now_iso
    db.flush()
    return plan


def apply_life_event(
    db: Session,
    plan: TrainingPlan,
    event: PlanLifeEvent,
    profile: AthleteProfile,
) -> list[PlannedWorkout]:
    """Adjust scheduled workouts around Holiday, Illness/Injury, or B-Race events."""
    start_iso = event.start_date
    end_iso = event.end_date or event.start_date
    now_iso = utc_now_iso()
    touched: list[PlannedWorkout] = []

    affected = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.scheduled_date >= start_iso,
            PlannedWorkout.scheduled_date <= end_iso,
            PlannedWorkout.status == "scheduled",
        )
        .all()
    )

    if event.event_type in {"holiday_pause", "illness_injury"}:
        for wo in affected:
            wo.status = "skipped"
            wo.subtitle = f"Paused ({event.title})"
            wo.updated_at = now_iso
            touched.append(wo)

        # Ease the first 7 days back after pause/illness
        return_start = (date.fromisoformat(end_iso) + timedelta(days=1)).isoformat()
        return_end = (date.fromisoformat(end_iso) + timedelta(days=7)).isoformat()
        scale = 0.70 if event.event_type == "illness_injury" else 0.85
        paces = training_paces(plan.current_vdot)
        easy_p = paces["easy"]
        post_workouts = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= return_start,
                PlannedWorkout.scheduled_date <= return_end,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for wo in post_workouts:
            wo.planned_distance_km = round(max(2.5, wo.planned_distance_km * scale), 1)
            if wo.is_quality_session and event.event_type == "illness_injury":
                wo.is_quality_session = False
                wo.workout_type = "easy"
                wo.title = "Return-to-Run Easy"
                wo.target_pace_sec_km = easy_p["target"]
                wo.target_pace_fast_sec_km = easy_p["fast"]
                wo.target_pace_slow_sec_km = easy_p["slow"]
                wo.steps_json = json.dumps(
                    [{"kind": "easy", "label": "Easy Return", "duration_type": "distance_m", "duration_value": int(wo.planned_distance_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": easy_p["fast"], "target_pace_slow_sec_km": easy_p["slow"], "target_hr_zone": 2}]
                )
            wo.subtitle = f"{wo.planned_distance_km:.1f}km · Return ramp ({int(scale * 100)}%)"
            wo.updated_at = now_iso
            touched.append(wo)

    elif event.event_type == "holiday_reduced":
        paces = training_paces(plan.current_vdot)
        easy_p = paces["easy"]
        for wo in affected:
            if wo.category == "run":
                wo.is_quality_session = False
                wo.workout_type = "easy"
                wo.planned_distance_km = round(max(3.0, wo.planned_distance_km * 0.65), 1)
                wo.title = "Holiday Maintenance Easy"
                wo.subtitle = f"{wo.planned_distance_km:.1f}km @ {format_pace(easy_p['target'], profile.unit_system)}"
                wo.target_pace_sec_km = easy_p["target"]
                wo.target_pace_fast_sec_km = easy_p["fast"]
                wo.target_pace_slow_sec_km = easy_p["slow"]
                wo.steps_json = json.dumps(
                    [{"kind": "easy", "label": "Holiday Easy", "duration_type": "distance_m", "duration_value": int(wo.planned_distance_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": easy_p["fast"], "target_pace_slow_sec_km": easy_p["slow"], "target_hr_zone": 2}]
                )
                wo.updated_at = now_iso
                touched.append(wo)

    elif event.event_type == "b_race":
        dist_km = round((event.distance_m or 10000) / 1000.0, 2)
        paces = training_paces(plan.current_vdot)
        tgt_p = paces["threshold"] if dist_km <= 12.0 else paces["half_marathon"]
        easy_p = paces["easy"]
        race_day_wo = next((w for w in affected if w.category in {"run", "race"}), None)
        if race_day_wo is None:
            wk = (
                db.query(PlanWeek)
                .filter(PlanWeek.plan_id == plan.id, PlanWeek.start_date <= start_iso, PlanWeek.end_date >= start_iso)
                .first()
            )
            if wk:
                race_day_wo = PlannedWorkout(
                    id=new_id("wo"),
                    plan_id=plan.id,
                    week_id=wk.id,
                    scheduled_date=start_iso,
                    category="race",
                    workout_type="race_b",
                    title=f"B-Race: {event.title}",
                    status="scheduled",
                )
                db.add(race_day_wo)
        if race_day_wo:
            race_day_wo.category = "race"
            race_day_wo.workout_type = "race_b"
            race_day_wo.title = f"B-Race: {event.title}"
            race_day_wo.planned_distance_km = dist_km
            race_day_wo.planned_duration_min = max(20, int(round(dist_km * tgt_p["target"] / 60.0)))
            race_day_wo.target_pace_sec_km = tgt_p["target"]
            race_day_wo.target_pace_fast_sec_km = tgt_p["fast"]
            race_day_wo.target_pace_slow_sec_km = tgt_p["slow"]
            race_day_wo.is_quality_session = True
            race_day_wo.subtitle = f"{dist_km:.1f}km tune-up @ {format_pace(tgt_p['target'], profile.unit_system)}"
            race_day_wo.steps_json = json.dumps(
                [{"kind": "work", "label": event.title, "duration_type": "distance_m", "duration_value": int(dist_km * 1000), "target_type": "pace", "target_pace_fast_sec_km": tgt_p["fast"], "target_pace_slow_sec_km": tgt_p["slow"], "target_hr_zone": 4}]
            )
            race_day_wo.updated_at = now_iso
            touched.append(race_day_wo)

        # Mini-taper 2 days before + recovery 1 day after
        b_d = date.fromisoformat(start_iso)
        pre_dates = {(b_d - timedelta(days=2)).isoformat(), (b_d - timedelta(days=1)).isoformat()}
        post_date = (b_d + timedelta(days=1)).isoformat()
        around = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date.in_(pre_dates | {post_date}),
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for wo in around:
            wo.is_quality_session = False
            wo.workout_type = "recovery" if wo.scheduled_date == post_date else "easy"
            wo.planned_distance_km = round(min(wo.planned_distance_km, 5.0), 1)
            wo.title = "Post-B-Race Recovery" if wo.scheduled_date == post_date else "B-Race Mini-Taper Shakeout"
            wo.target_pace_sec_km = easy_p["target"]
            wo.target_pace_fast_sec_km = easy_p["fast"]
            wo.target_pace_slow_sec_km = easy_p["slow"]
            wo.subtitle = f"{wo.planned_distance_km:.1f}km easy shakeout"
            wo.updated_at = now_iso
            touched.append(wo)

    db.flush()
    return touched


def handle_workout_status(
    db: Session,
    workout: PlannedWorkout,
    action: str,
) -> dict[str, Any]:
    """Handle complete/skip/missed/shift_tomorrow/rebalance_week actions."""
    now_iso = utc_now_iso()
    if action in {"complete", "skip", "missed", "scheduled"}:
        status_map = {"complete": "completed", "skip": "skipped", "missed": "missed", "scheduled": "scheduled"}
        workout.status = status_map[action]
        workout.updated_at = now_iso
        db.flush()
        return {"workout_id": workout.id, "status": workout.status, "action": action}

    if action == "shift_tomorrow":
        tomorrow = (date.fromisoformat(workout.scheduled_date) + timedelta(days=1)).isoformat()
        res = apply_reschedule_plan(db, workout, tomorrow, mode="smart_busy", full_week_action="stack")
        return {"workout_id": workout.id, "status": workout.status, "action": action, **res}

    if action == "rebalance_week":
        workout.status = "missed"
        workout.updated_at = now_iso
        # Drop lowest-priority easy run later in same week if any, to protect key sessions without stacking
        today_iso = date.today().isoformat()
        week_easy = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.week_id == workout.week_id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.is_quality_session == False,  # noqa: E712
                PlannedWorkout.category == "run",
                PlannedWorkout.id != workout.id,
            )
            .order_by(PlannedWorkout.planned_distance_km.asc())
            .first()
        )
        dropped_id = None
        if week_easy and workout.is_quality_session:
            # Replace sacrificed easy run with the missed quality workout
            target_d = week_easy.scheduled_date
            week_easy.status = "skipped"
            week_easy.subtitle = "Replaced to rebalance week"
            week_easy.updated_at = now_iso
            dropped_id = week_easy.id
            workout.scheduled_date = target_d
            workout.status = "scheduled"
        db.flush()
        return {"workout_id": workout.id, "dropped_easy_id": dropped_id, "action": action}

    return {"workout_id": workout.id, "status": workout.status}

"""Smart guardrails & 1-tap adaptation engine (Pace Insights, Fatigue/Cross-Sport, Missed Runs)."""

from __future__ import annotations

from datetime import date, timedelta
import json
from statistics import mean
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    Activity,
    AdaptationProposal,
    AthleteProfile,
    DailyReadiness,
    PlannedWorkout,
    Shoe,
    TrainingPlan,
    new_id,
    utc_now_iso,
)
from .plan_generator import repace_future_workouts
from .vdot import format_duration, format_pace, predict_race_time, training_paces, vdot_from_performance


def _best_work_pace_from_splits(activity: Activity, workout: PlannedWorkout) -> float | None:
    """For interval workouts, estimate work-interval pace from laps or fastest qualifying splits."""
    if workout.workout_type not in {"intervals", "hills"}:
        return activity.avg_pace_sec_km

    try:
        laps = json.loads(getattr(activity, "laps_json", "[]") or "[]")
    except json.JSONDecodeError:
        laps = []
    try:
        splits = json.loads(activity.splits_json or "[]")
    except json.JSONDecodeError:
        splits = []

    if isinstance(laps, list) and laps:
        work_paces = [
            float(lap["pace_sec_km"])
            for lap in laps
            if isinstance(lap, dict)
            and str(lap.get("type") or "").upper() == "WORK"
            and lap.get("pace_sec_km")
            and float(lap["pace_sec_km"]) > 120
        ]
        if len(work_paces) >= 2:
            return mean(work_paces)
        lap_paces = [
            float(lap["pace_sec_km"])
            for lap in laps
            if isinstance(lap, dict) and lap.get("pace_sec_km") and float(lap["pace_sec_km"]) > 120
        ]
        if len(lap_paces) >= 3:
            lap_paces.sort()
            return mean(lap_paces[: max(2, len(lap_paces) // 2)])

    if not splits:
        return activity.avg_pace_sec_km

    paces = [
        float(s["pace_sec_km"])
        for s in splits
        if isinstance(s, dict) and s.get("pace_sec_km") and float(s["pace_sec_km"]) > 120
    ]
    if len(paces) < 3:
        return activity.avg_pace_sec_km
    paces.sort()
    fast_half = paces[: max(2, len(paces) // 2)]
    return mean(fast_half)


def match_activity_to_workout(db: Session, activity: Activity, profile: AthleteProfile) -> PlannedWorkout | None:
    """Match a running Activity to the closest PlannedWorkout (±1 day) and score compliance."""
    if not activity.is_running or activity.distance_m <= 0:
        return None

    act_date = date.fromisoformat(activity.local_date)
    candidate_dates = [
        activity.local_date,
        (act_date - timedelta(days=1)).isoformat(),
        (act_date + timedelta(days=1)).isoformat(),
    ]

    candidates = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.scheduled_date.in_(candidate_dates),
            PlannedWorkout.category.in_(["run", "race"]),
            PlannedWorkout.status.in_(["scheduled", "missed"]),
        )
        .all()
    )
    if not candidates:
        return None

    # Prefer exact date match, then closest planned distance
    act_km = activity.distance_m / 1000.0
    candidates.sort(
        key=lambda w: (
            0 if w.scheduled_date == activity.local_date else 1,
            abs(w.planned_distance_km - act_km),
        )
    )
    wo = candidates[0]
    now_iso = utc_now_iso()

    wo.status = "completed"
    wo.matched_activity_id = activity.id
    wo.updated_at = now_iso
    activity.matched_workout_id = wo.id

    # Distance compliance score (0..100)
    if wo.planned_distance_km > 0:
        dist_ratio = min(1.3, act_km / wo.planned_distance_km)
        dist_score = max(0.0, 100.0 - abs(1.0 - dist_ratio) * 120.0)
    else:
        dist_score = 90.0

    # Pace delta vs target midpoint (negative = faster than target, positive = slower)
    pace_delta_pct = None
    eval_pace = _best_work_pace_from_splits(activity, wo)
    if eval_pace and wo.target_pace_sec_km:
        pace_delta_pct = round(((eval_pace - wo.target_pace_sec_km) / wo.target_pace_sec_km) * 100.0, 2)
        pace_penalty = max(0.0, abs(pace_delta_pct) - 3.0) * 3.0
    else:
        pace_penalty = 0.0

    activity.pace_delta_pct = pace_delta_pct
    activity.compliance_score = round(max(10.0, min(100.0, dist_score - pace_penalty)), 1)
    activity.updated_at = now_iso

    # Assign default shoe if unset and credit logged_km
    if not activity.shoe_id:
        default_shoe = (
            db.query(Shoe).filter(Shoe.retired == False).order_by(Shoe.is_default.desc()).first()  # noqa: E712
        )
        if default_shoe:
            activity.shoe_id = default_shoe.id
            default_shoe.logged_km = round(default_shoe.logged_km + act_km, 2)
            default_shoe.updated_at = now_iso

    db.flush()
    return wo


def _has_pending_proposal(db: Session, plan_id: str, proposal_type: str) -> bool:
    return (
        db.query(AdaptationProposal.id)
        .filter(
            AdaptationProposal.plan_id == plan_id,
            AdaptationProposal.proposal_type == proposal_type,
            AdaptationProposal.status == "pending",
        )
        .first()
        is not None
    )


def evaluate_adaptations(db: Session, profile: AthleteProfile) -> list[AdaptationProposal]:
    """Evaluate Pace Insights, Cross-Sport/Readiness fatigue guardrails, and missed runs."""
    plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
    if not plan:
        return []

    created: list[AdaptationProposal] = []
    now_iso = utc_now_iso()
    today = date.today()
    today_iso = today.isoformat()

    # 1) Pace Insights (from last 3 completed quality workouts or recent race/TT)
    recent_quality = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.status == "completed",
            PlannedWorkout.is_quality_session == True,  # noqa: E712
            PlannedWorkout.matched_activity_id.isnot(None),
        )
        .order_by(PlannedWorkout.scheduled_date.desc())
        .limit(3)
        .all()
    )

    if len(recent_quality) >= 2 and not (
        _has_pending_proposal(db, plan.id, "pace_upgrade")
        or _has_pending_proposal(db, plan.id, "pace_downgrade")
    ):
        pairs = []
        for wo in recent_quality:
            act = db.get(Activity, wo.matched_activity_id)
            if act and act.pace_delta_pct is not None:
                pairs.append((wo, act))

        faster = [(wo, act) for wo, act in pairs if act.pace_delta_pct <= -2.5 and (act.rpe is None or act.rpe <= 8)]
        slower = [
            (wo, act)
            for wo, act in pairs
            if act.pace_delta_pct >= 3.5 or (act.rpe is not None and act.rpe >= 9 and act.pace_delta_pct > 1.0)
        ]

        if len(faster) >= 2:
            avg_gain_pct = abs(mean(act.pace_delta_pct for _, act in faster))
            vdot_bump = round(min(1.5, max(0.5, avg_gain_pct * 0.25)), 1)
            old_vdot = round(plan.current_vdot, 1)
            new_vdot = round(min(85.0, old_vdot + vdot_bump), 1)
            old_pred = predict_race_time(old_vdot, plan.target_distance_m)
            new_pred = predict_race_time(new_vdot, plan.target_distance_m)
            old_paces = training_paces(old_vdot)
            new_paces = training_paces(new_vdot)

            prop = AdaptationProposal(
                id=new_id("prop"),
                plan_id=plan.id,
                proposal_type="pace_upgrade",
                status="pending",
                title=f"Pace Insight: Fitness Up (+{vdot_bump:.1f} VDOT)",
                summary=(
                    f"You beat target paces by {avg_gain_pct:.1f}% across {len(faster)} recent quality sessions "
                    f"with controlled effort. Predicted finish improves from {format_duration(old_pred)} "
                    f"to {format_duration(new_pred)}."
                ),
                rationale_json=json.dumps(
                    {
                        "evidence": [
                            f"{wo.title} ({act.local_date}): {act.pace_delta_pct:+.1f}% vs target"
                            for wo, act in faster
                        ],
                        "before_threshold": format_pace(old_paces["threshold"]["target"], profile.unit_system),
                        "after_threshold": format_pace(new_paces["threshold"]["target"], profile.unit_system),
                        "before_prediction": format_duration(old_pred),
                        "after_prediction": format_duration(new_pred),
                    }
                ),
                changes_json=json.dumps({"action": "update_vdot", "new_vdot": new_vdot}),
                old_vdot=old_vdot,
                new_vdot=new_vdot,
                created_at=now_iso,
            )
            db.add(prop)
            created.append(prop)

        elif len(slower) >= 2:
            avg_slow_pct = mean(max(1.0, act.pace_delta_pct) for _, act in slower)
            vdot_drop = round(min(1.5, max(0.5, avg_slow_pct * 0.2)), 1)
            old_vdot = round(plan.current_vdot, 1)
            new_vdot = round(max(20.0, old_vdot - vdot_drop), 1)
            old_pred = predict_race_time(old_vdot, plan.target_distance_m)
            new_pred = predict_race_time(new_vdot, plan.target_distance_m)
            old_paces = training_paces(old_vdot)
            new_paces = training_paces(new_vdot)

            prop = AdaptationProposal(
                id=new_id("prop"),
                plan_id=plan.id,
                proposal_type="pace_downgrade",
                status="pending",
                title=f"Pace Insight: Dial Back Targets (-{vdot_drop:.1f} VDOT)",
                summary=(
                    f"Recent quality sessions ran {avg_slow_pct:.1f}% slower than target or at high strain. "
                    f"Easing paces slightly keeps sessions sustainable and protects long-term gains."
                ),
                rationale_json=json.dumps(
                    {
                        "evidence": [
                            f"{wo.title} ({act.local_date}): {act.pace_delta_pct:+.1f}% vs target"
                            for wo, act in slower
                        ],
                        "before_threshold": format_pace(old_paces["threshold"]["target"], profile.unit_system),
                        "after_threshold": format_pace(new_paces["threshold"]["target"], profile.unit_system),
                        "before_prediction": format_duration(old_pred),
                        "after_prediction": format_duration(new_pred),
                    }
                ),
                changes_json=json.dumps({"action": "update_vdot", "new_vdot": new_vdot}),
                old_vdot=old_vdot,
                new_vdot=new_vdot,
                created_at=now_iso,
            )
            db.add(prop)
            created.append(prop)

    # 2) Fatigue & Cross-Sport Readiness Guardrail
    if not _has_pending_proposal(db, plan.id, "fatigue_adjust"):
        latest_r = db.query(DailyReadiness).order_by(DailyReadiness.date.desc()).first()
        horizon = (today + timedelta(days=2)).isoformat()
        next_hard = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.scheduled_date <= horizon,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.is_quality_session == True,  # noqa: E712
            )
            .order_by(PlannedWorkout.scheduled_date.asc())
            .first()
        )
        yday_iso = (today - timedelta(days=1)).isoformat()
        recent_cross = (
            db.query(Activity)
            .filter(Activity.is_running == False, Activity.local_date >= yday_iso)  # noqa: E712
            .all()
        )
        recent_day_acts = (
            db.query(Activity)
            .filter(Activity.local_date >= yday_iso)
            .all()
        )
        high_sore = next(
            (a for a in recent_day_acts if a.soreness_score is not None and a.soreness_score >= 4),
            None,
        )
        recent_readiness = (
            db.query(DailyReadiness)
            .filter(DailyReadiness.date >= yday_iso)
            .order_by(DailyReadiness.date.desc())
            .all()
        )
        high_morning_sore = next(
            (r for r in recent_readiness if r.soreness_score is not None and r.soreness_score >= 4),
            None,
        )

        recent_3d_readiness = (
            db.query(DailyReadiness)
            .filter(DailyReadiness.date >= (today - timedelta(days=2)).isoformat())
            .order_by(DailyReadiness.date.desc())
            .all()
        )
        sleep_vals = [float(r.sleep_hours) for r in recent_3d_readiness if r.sleep_hours is not None and r.sleep_hours > 0]
        target_sleep = float(getattr(profile, "sleep_target_hours", 7.5) or 7.5)

        triggered_reasons: list[str] = []
        if latest_r and latest_r.readiness_score < 55.0:
            triggered_reasons.append(f"Readiness score dipped to {latest_r.readiness_score:.0f}/100 ({latest_r.readiness_status})")
        if latest_r and latest_r.acwr > 1.45:
            triggered_reasons.append(f"Acute:Chronic load spike at {latest_r.acwr:.2f}")
        if high_sore:
            triggered_reasons.append(f"High leg soreness ({high_sore.soreness_score}/5) logged on {high_sore.local_date}")
        elif high_morning_sore:
            triggered_reasons.append(
                f"High morning leg soreness ({high_morning_sore.soreness_score}/5) logged on {high_morning_sore.date}"
            )
        if len(sleep_vals) >= 2 and mean(sleep_vals) < target_sleep - 1.25:
            triggered_reasons.append(
                f"Poor sleep recovery (3-night avg {mean(sleep_vals):.1f}h vs {target_sleep:.1f}h target)"
            )
        elif latest_r and latest_r.sleep_hours is not None and latest_r.sleep_hours < 5.5:
            triggered_reasons.append(f"Short sleep ({latest_r.sleep_hours:.1f}h vs {target_sleep:.1f}h target)")
        if recent_cross and latest_r and latest_r.cross_sport_load > 35:
            sports = ", ".join(sorted({a.sport_type.title() for a in recent_cross}))
            triggered_reasons.append(f"Heavy cross-sport load ({sports}: {latest_r.cross_sport_load:.0f} load)")

        if next_hard and triggered_reasons:
            prop = AdaptationProposal(
                id=new_id("prop"),
                plan_id=plan.id,
                proposal_type="fatigue_adjust",
                status="pending",
                title=f"Recovery Guardrail: Ease {next_hard.title}",
                summary=(
                    f"{' · '.join(triggered_reasons)}. Converting {next_hard.scheduled_date}'s "
                    f"'{next_hard.title}' into an Easy Aerobic Recovery run protects injury risk."
                ),
                rationale_json=json.dumps(
                    {
                        "evidence": triggered_reasons,
                        "before_workout": f"{next_hard.title} ({next_hard.planned_distance_km:.1f}km)",
                        "after_workout": f"Easy Recovery Run ({round(max(4.0, next_hard.planned_distance_km * 0.75), 1)}km)",
                    }
                ),
                changes_json=json.dumps(
                    {
                        "action": "swap_to_easy",
                        "workout_id": next_hard.id,
                        "distance_scale": 0.75,
                    }
                ),
                created_at=now_iso,
            )
            db.add(prop)
            created.append(prop)

    # 3) Missed-Run Rebalancer
    if not _has_pending_proposal(db, plan.id, "missed_run_rebalance"):
        past_7 = (today - timedelta(days=7)).isoformat()
        stale_missed = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= past_7,
                PlannedWorkout.scheduled_date < today_iso,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        if len(stale_missed) >= 2:
            next_7 = (today + timedelta(days=7)).isoformat()
            prop = AdaptationProposal(
                id=new_id("prop"),
                plan_id=plan.id,
                proposal_type="missed_run_rebalance",
                status="pending",
                title=f"Rebalance Week ({len(stale_missed)} Missed Runs)",
                summary=(
                    f"Detected {len(stale_missed)} uncompleted runs in the past 7 days. "
                    "Mark them missed and trim the next 7 days by 15% so you ease back cleanly without chasing lost mileage."
                ),
                rationale_json=json.dumps(
                    {
                        "evidence": [f"Unlogged: {w.title} on {w.scheduled_date}" for w in stale_missed],
                        "before_volume": "100% scheduled next 7 days",
                        "after_volume": "85% progressive return volume",
                    }
                ),
                changes_json=json.dumps(
                    {
                        "action": "rebalance_missed",
                        "missed_ids": [w.id for w in stale_missed],
                        "until_date": next_7,
                        "volume_scale": 0.85,
                    }
                ),
                created_at=now_iso,
            )
            db.add(prop)
            created.append(prop)

    db.flush()
    return created


def accept_proposal(
    db: Session,
    proposal: AdaptationProposal,
    profile: AthleteProfile,
) -> dict[str, Any]:
    """Atomically apply an AdaptationProposal and return mutation summary."""
    if proposal.status != "pending":
        return {"already_resolved": True, "status": proposal.status}

    plan = db.get(TrainingPlan, proposal.plan_id)
    if not plan:
        proposal.status = "dismissed"
        proposal.resolved_at = utc_now_iso()
        db.flush()
        return {"error": "Associated plan no longer exists"}

    changes = json.loads(proposal.changes_json or "{}")
    action = changes.get("action")
    now_iso = utc_now_iso()
    touched_count = 0

    if action == "update_vdot":
        new_vdot = float(changes["new_vdot"])
        updated = repace_future_workouts(db, plan, new_vdot, profile)
        touched_count = len(updated)

    elif action == "swap_to_easy":
        wo = db.get(PlannedWorkout, changes.get("workout_id"))
        if wo and wo.status == "scheduled":
            paces = training_paces(plan.current_vdot)
            easy_p = paces["easy"]
            scale = float(changes.get("distance_scale", 0.75))
            wo.is_quality_session = False
            wo.workout_type = "easy"
            wo.title = "Adapted Easy Recovery Run"
            wo.planned_distance_km = round(max(3.5, wo.planned_distance_km * scale), 1)
            wo.planned_duration_min = max(20, int(round(wo.planned_distance_km * easy_p["target"] / 60.0)))
            wo.target_pace_sec_km = easy_p["target"]
            wo.target_pace_fast_sec_km = easy_p["fast"]
            wo.target_pace_slow_sec_km = easy_p["slow"]
            wo.subtitle = f"{wo.planned_distance_km:.1f}km @ {format_pace(easy_p['target'], profile.unit_system)} (Adapted)"
            wo.steps_json = json.dumps(
                [
                    {
                        "kind": "easy",
                        "label": "Adapted Easy",
                        "duration_type": "distance_m",
                        "duration_value": int(round(wo.planned_distance_km * 1000)),
                        "target_type": "pace",
                        "target_pace_fast_sec_km": easy_p["fast"],
                        "target_pace_slow_sec_km": easy_p["slow"],
                        "target_hr_zone": 2,
                    }
                ]
            )
            wo.updated_at = now_iso
            touched_count = 1

    elif action == "rebalance_missed":
        missed_ids = changes.get("missed_ids", [])
        until_date = changes.get("until_date", (date.today() + timedelta(days=7)).isoformat())
        scale = float(changes.get("volume_scale", 0.85))
        today_iso = date.today().isoformat()
        for mid in missed_ids:
            mwo = db.get(PlannedWorkout, mid)
            if mwo and mwo.status == "scheduled":
                mwo.status = "missed"
                mwo.updated_at = now_iso
                touched_count += 1
        upcoming = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.scheduled_date <= until_date,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for uwo in upcoming:
            uwo.planned_distance_km = round(max(3.0, uwo.planned_distance_km * scale), 1)
            uwo.updated_at = now_iso
            touched_count += 1

    elif action == "reduce_week":
        scale = float(changes.get("volume_scale", 0.80))
        today_iso = date.today().isoformat()
        until_date = (date.today() + timedelta(days=7)).isoformat()
        upcoming = (
            db.query(PlannedWorkout)
            .filter(
                PlannedWorkout.plan_id == plan.id,
                PlannedWorkout.scheduled_date >= today_iso,
                PlannedWorkout.scheduled_date <= until_date,
                PlannedWorkout.status == "scheduled",
                PlannedWorkout.category == "run",
            )
            .all()
        )
        for uwo in upcoming:
            uwo.planned_distance_km = round(max(3.0, uwo.planned_distance_km * scale), 1)
            uwo.updated_at = now_iso
            touched_count += 1

    proposal.status = "accepted"
    proposal.resolved_at = now_iso
    db.flush()
    return {
        "accepted": True,
        "action": action,
        "touched_workouts": touched_count,
        "intervals_sync_recommended": bool(profile.intervals_auto_sync and profile.intervals_api_key),
    }


def dismiss_proposal(db: Session, proposal: AdaptationProposal) -> AdaptationProposal:
    proposal.status = "dismissed"
    proposal.resolved_at = utc_now_iso()
    db.flush()
    return proposal

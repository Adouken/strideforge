"""Auto-assess current running fitness & volume baseline from synced history."""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from sqlalchemy.orm import Session

from ..models import Activity, AthleteProfile, DailyReadiness
from .vdot import vdot_from_performance


def assess_baseline(db: Session, profile: AthleteProfile, lookback_days: int = 90) -> dict[str, object]:
    """Inspect recent running history & biometrics to gauge current fitness and starting volume."""
    today = date.today()
    cutoff = (today - timedelta(days=lookback_days)).isoformat()
    cutoff_28 = (today - timedelta(days=28)).isoformat()

    runs = (
        db.query(Activity)
        .filter(Activity.is_running == True, Activity.local_date >= cutoff)  # noqa: E712
        .order_by(Activity.local_date.desc())
        .all()
    )

    recent_28_runs = [r for r in runs if r.local_date >= cutoff_28]
    weekly_km_4w = sum(r.distance_m for r in recent_28_runs) / 4000.0 if recent_28_runs else 0.0
    longest_run_km = max((r.distance_m / 1000.0 for r in recent_28_runs), default=0.0)
    runs_per_week = len(recent_28_runs) / 4.0 if recent_28_runs else 0.0

    candidates: list[tuple[float, float]] = []
    efficiencies: list[float] = []
    best_efforts: list[dict[str, object]] = []

    for r in runs:
        if r.distance_m >= 3000 and r.duration_s >= 600:
            raw_vdot = vdot_from_performance(r.distance_m, r.duration_s)
            # Submaximal easy runs with low HR under-represent race VDOT; apply bounded plausibility lift
            hr_adj = raw_vdot
            if r.avg_hr and profile.max_hr > 120:
                hr_ratio = r.avg_hr / float(profile.max_hr)
                if 0.60 <= hr_ratio < 0.80:
                    hr_adj = min(85.0, raw_vdot * (1.0 + (0.83 - hr_ratio) * 0.45))
                elif hr_ratio < 0.60:
                    continue

            try:
                days_ago = max(0, (today - date.fromisoformat(r.local_date)).days)
            except ValueError:
                days_ago = 30
            recency_weight = max(0.35, 1.0 - (days_ago / max(lookback_days, 1)) * 0.6)
            candidates.append((hr_adj, recency_weight))
            best_efforts.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "date": r.local_date,
                    "distance_km": round(r.distance_m / 1000.0, 2),
                    "duration_s": r.duration_s,
                    "implied_vdot": round(hr_adj, 1),
                }
            )

        if r.avg_hr and r.avg_hr > 80 and r.duration_s > 0 and r.distance_m > 1000:
            m_per_min = r.distance_m / (r.duration_s / 60.0)
            efficiencies.append(m_per_min / r.avg_hr)

    latest_vo2 = (
        db.query(DailyReadiness)
        .filter(DailyReadiness.vo2_max.isnot(None))
        .order_by(DailyReadiness.date.desc())
        .first()
    )

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        # Weight top sustained efforts so slow recovery runs don't drag down fitness estimate
        take_n = max(1, min(3, (len(candidates) + 2) // 3))
        top_slice = candidates[:take_n]
        w_sum = sum(w for _, w in top_slice)
        estimated_vdot = round(sum(v * w for v, w in top_slice) / max(w_sum, 1e-6), 1)
        confidence = "high" if len(candidates) >= 5 else "medium"
        source = "apple_health_runs"
    elif latest_vo2 and latest_vo2.vo2_max:
        estimated_vdot = round(max(24.0, min(80.0, float(latest_vo2.vo2_max) * 0.94)), 1)
        confidence = "medium"
        source = "apple_health_vo2max"
    else:
        estimated_vdot = round(float(profile.current_vdot or 42.0), 1)
        confidence = "low"
        source = profile.vdot_source or "default"

    best_efforts.sort(key=lambda item: float(item["implied_vdot"]), reverse=True)

    rec_days = 4
    if runs_per_week >= 4.5:
        rec_days = 5
    elif 0 < runs_per_week < 2.8:
        rec_days = 3

    rec_start_km = round(max(15.0, min(90.0, weekly_km_4w * 1.05 if weekly_km_4w >= 12.0 else 22.0)), 1)
    rec_diff = "balanced"
    if weekly_km_4w >= 45.0 and estimated_vdot >= 46.0:
        rec_diff = "challenging"

    return {
        "estimated_vdot": estimated_vdot,
        "confidence": confidence,
        "source": source,
        "analyzed_runs_90d": len(runs),
        "avg_weekly_km_4w": round(weekly_km_4w, 1),
        "longest_run_km_4w": round(longest_run_km, 1),
        "avg_runs_per_week": round(runs_per_week, 1),
        "aerobic_efficiency": round(median(efficiencies), 3) if efficiencies else None,
        "apple_health_vo2_max": round(float(latest_vo2.vo2_max), 1) if latest_vo2 and latest_vo2.vo2_max else None,
        "best_efforts": best_efforts[:5],
        "recommended": {
            "days_per_week": rec_days,
            "starting_weekly_km": rec_start_km,
            "difficulty": rec_diff,
        },
    }

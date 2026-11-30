"""Multi-sport training load (TRIMP / sRPE), EWMA ACWR, and daily readiness engine."""

from __future__ import annotations

from datetime import date, timedelta
import math
from statistics import mean
from sqlalchemy.orm import Session

from ..models import Activity, AthleteProfile, DailyReadiness, utc_now_iso

SPORT_FACTORS: dict[str, float] = {
    "running": 1.00,
    "padel": 0.85,
    "tennis": 0.85,
    "squash": 0.90,
    "hiit": 0.95,
    "cycling": 0.75,
    "rowing": 0.82,
    "swimming": 0.80,
    "strength": 0.60,
    "hiking": 0.50,
    "walking": 0.30,
    "mobility": 0.20,
    "other": 0.65,
}


def compute_activity_load(
    sport_type: str,
    duration_s: int,
    avg_hr: float | None = None,
    max_hr: int = 190,
    resting_hr: int = 56,
    rpe: int | None = None,
) -> float:
    """Compute unified load score (Banister TRIMP when HR present, else sport-calibrated sRPE)."""
    dur_min = max(0.0, duration_s / 60.0)
    if dur_min <= 0.0:
        return 0.0

    factor = SPORT_FACTORS.get(sport_type.lower(), 0.70)
    if avg_hr and max_hr > resting_hr + 20:
        hrr = max(0.05, min(1.05, (avg_hr - resting_hr) / float(max_hr - resting_hr)))
        trimp = dur_min * hrr * 0.64 * math.exp(1.92 * hrr)
        # Scale slightly for non-impact sports so running neuromuscular tax isn't dwarfed
        impact_scale = 1.0 if sport_type == "running" else min(1.0, factor + 0.12)
        return round(trimp * impact_scale, 1)

    rpe_val = float(rpe) if rpe is not None else (6.0 if sport_type == "running" else 5.5)
    # 45 min easy/moderate run ~ 45 load points
    return round(dur_min * factor * (0.55 + 0.11 * rpe_val), 1)


def recalculate_readiness_series(
    db: Session,
    profile: AthleteProfile,
    days: int = 60,
) -> DailyReadiness:
    """Recalculate multi-sport daily loads, 7d/28d EWMA ACWR, and Readiness scores."""
    today = date.today()
    start_day = today - timedelta(days=max(days, 35))
    start_iso = start_day.isoformat()
    today_iso = today.isoformat()

    activities = (
        db.query(Activity)
        .filter(Activity.local_date >= start_iso, Activity.local_date <= today_iso)
        .all()
    )
    existing_rows = {
        row.date: row
        for row in db.query(DailyReadiness)
        .filter(DailyReadiness.date >= start_iso, DailyReadiness.date <= today_iso)
        .all()
    }

    loads_by_day: dict[str, tuple[float, float]] = {}
    max_soreness_by_day: dict[str, int] = {}
    high_rpe_by_day: dict[str, int] = {}

    for act in activities:
        if act.training_load <= 0 and act.duration_s > 0:
            act.training_load = compute_activity_load(
                act.sport_type,
                act.duration_s,
                act.avg_hr,
                profile.max_hr,
                profile.resting_hr,
                act.rpe,
            )
        run_l, cross_l = loads_by_day.get(act.local_date, (0.0, 0.0))
        if act.is_running:
            run_l += act.training_load
        else:
            cross_l += act.training_load
        loads_by_day[act.local_date] = (run_l, cross_l)

        if act.soreness_score is not None:
            max_soreness_by_day[act.local_date] = max(max_soreness_by_day.get(act.local_date, 0), act.soreness_score)
        if act.rpe is not None:
            high_rpe_by_day[act.local_date] = max(high_rpe_by_day.get(act.local_date, 0), act.rpe)

    hrv_samples: list[float] = []
    rhr_samples: list[float] = []

    alpha_acute = 2.0 / (7.0 + 1.0)
    alpha_chronic = 2.0 / (28.0 + 1.0)
    acute = 0.0
    chronic = 20.0  # Sensible floor so day-1 ACWR does not explode to infinity

    total_days = (today - start_day).days + 1
    now_iso = utc_now_iso()
    latest_row: DailyReadiness | None = None

    for offset in range(total_days):
        cur_date = (start_day + timedelta(days=offset)).isoformat()
        row = existing_rows.get(cur_date)
        if row is None:
            row = DailyReadiness(date=cur_date, source="computed", updated_at=now_iso)
            db.add(row)
            existing_rows[cur_date] = row

        run_l, cross_l = loads_by_day.get(cur_date, (0.0, 0.0))
        tot_l = round(run_l + cross_l, 1)
        row.running_load = round(run_l, 1)
        row.cross_sport_load = round(cross_l, 1)
        row.total_load = tot_l

        if offset == 0 and tot_l > 0:
            acute = tot_l
            chronic = max(18.0, tot_l)
        else:
            acute = alpha_acute * tot_l + (1.0 - alpha_acute) * acute
            chronic = alpha_chronic * tot_l + (1.0 - alpha_chronic) * chronic

        acwr = acute / max(chronic, 12.0)
        row.acute_load = round(acute, 1)
        row.chronic_load = round(chronic, 1)
        row.acwr = round(acwr, 2)

        score = 80.0
        # HRV deviation vs rolling baseline
        if row.hrv_ms is not None and row.hrv_ms > 0:
            if len(hrv_samples) >= 3:
                base_hrv = mean(hrv_samples[-28:])
                pct_diff = (row.hrv_ms - base_hrv) / max(base_hrv, 1.0)
                score += max(-22.0, min(12.0, pct_diff * 55.0))
            hrv_samples.append(row.hrv_ms)

        # Resting HR elevation vs rolling baseline
        if row.resting_hr is not None and row.resting_hr > 0:
            base_rhr = mean(rhr_samples[-28:]) if len(rhr_samples) >= 3 else float(profile.resting_hr)
            delta_rhr = row.resting_hr - base_rhr
            if delta_rhr > 1.5:
                score -= min(18.0, (delta_rhr - 1.5) * 2.5)
            elif delta_rhr < -1.0:
                score += min(5.0, abs(delta_rhr) * 1.5)
            rhr_samples.append(row.resting_hr)

        # Sleep bonus / penalty
        if row.sleep_hours is not None and row.sleep_hours > 0:
            if row.sleep_hours < 7.0:
                score -= min(18.0, (7.0 - row.sleep_hours) * 7.5)
            elif row.sleep_hours >= 7.8:
                score += min(6.0, (row.sleep_hours - 7.5) * 4.0)

        # ACWR spike penalty (including cross-sport load like Padel)
        if acwr > 1.30:
            score -= min(24.0, (acwr - 1.30) * 45.0)
        elif 0.85 <= acwr <= 1.20:
            score += 4.0

        # Recent soreness carry-over (activities + morning check-ins today & yesterday)
        yday_iso = (date.fromisoformat(cur_date) - timedelta(days=1)).isoformat()
        yday_row = existing_rows.get(yday_iso)
        recent_sore = max(
            max_soreness_by_day.get(cur_date, 0),
            max_soreness_by_day.get(yday_iso, 0),
            row.soreness_score or 0,
            (yday_row.soreness_score or 0) if yday_row else 0,
        )
        if recent_sore >= 3:
            score -= (recent_sore - 2) * 8.0

        # Morning subjective energy score (1..5)
        if row.energy_score is not None:
            if row.energy_score <= 2:
                score -= (3 - row.energy_score) * 6.0
            elif row.energy_score >= 4:
                score += (row.energy_score - 3) * 3.0

        score = round(max(10.0, min(100.0, score)), 1)
        row.readiness_score = score
        if score >= 80.0:
            row.readiness_status = "optimal"
        elif score >= 65.0:
            row.readiness_status = "good"
        elif score >= 50.0:
            row.readiness_status = "caution"
        else:
            row.readiness_status = "recover"
        row.updated_at = now_iso
        latest_row = row

    db.flush()
    assert latest_row is not None
    return latest_row

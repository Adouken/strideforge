"""Multi-sport training load (TRIMP / sRPE), EWMA ACWR, and daily readiness engine."""

from __future__ import annotations

from datetime import date, timedelta
import math
from statistics import mean
from typing import Any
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
    target_sleep = float(getattr(profile, "sleep_target_hours", 7.5) or 7.5)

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
        cur_day = start_day + timedelta(days=offset)
        cur_date = cur_day.isoformat()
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
        factors: list[dict[str, Any]] = [
            {"factor": "base", "label": "Baseline", "delta": 80.0, "detail": "Starting recovery score"}
        ]

        # HRV deviation vs rolling baseline
        if row.hrv_ms is not None and row.hrv_ms > 0:
            if len(hrv_samples) >= 3:
                base_hrv = mean(hrv_samples[-28:])
                pct_diff = (row.hrv_ms - base_hrv) / max(base_hrv, 1.0)
                hrv_delta = round(max(-22.0, min(12.0, pct_diff * 55.0)), 1)
                score += hrv_delta
                factors.append(
                    {
                        "factor": "hrv",
                        "label": "HRV vs 28d Baseline",
                        "delta": hrv_delta,
                        "detail": f"{row.hrv_ms:.0f} ms vs {base_hrv:.0f} ms avg",
                    }
                )
            hrv_samples.append(row.hrv_ms)

        # Resting HR elevation vs rolling baseline
        if row.resting_hr is not None and row.resting_hr > 0:
            base_rhr = mean(rhr_samples[-28:]) if len(rhr_samples) >= 3 else float(profile.resting_hr)
            delta_rhr = row.resting_hr - base_rhr
            rhr_delta = 0.0
            if delta_rhr > 1.5:
                rhr_delta = -round(min(18.0, (delta_rhr - 1.5) * 2.5), 1)
            elif delta_rhr < -1.0:
                rhr_delta = round(min(5.0, abs(delta_rhr) * 1.5), 1)
            score += rhr_delta
            factors.append(
                {
                    "factor": "resting_hr",
                    "label": "Resting HR",
                    "delta": rhr_delta,
                    "detail": f"{row.resting_hr:.0f} bpm vs {base_rhr:.0f} bpm base",
                }
            )
            rhr_samples.append(row.resting_hr)

        # Last night sleep vs configurable target_sleep
        if row.sleep_hours is not None and row.sleep_hours > 0:
            deficit = target_sleep - row.sleep_hours
            sleep_delta = 0.0
            if deficit > 0.25:
                sleep_delta = -round(min(18.0, deficit * 7.5), 1)
            elif row.sleep_hours >= target_sleep + 0.3:
                sleep_delta = round(min(6.0, (row.sleep_hours - target_sleep) * 4.0), 1)
            score += sleep_delta
            factors.append(
                {
                    "factor": "sleep",
                    "label": "Last Night Sleep",
                    "delta": sleep_delta,
                    "detail": f"{row.sleep_hours:.1f}h vs {target_sleep:.1f}h goal",
                }
            )

        # 3-night cumulative sleep debt penalty
        recent_3_sleep: list[float] = []
        for back in (2, 1, 0):
            d_k = (cur_day - timedelta(days=back)).isoformat()
            r_k = existing_rows.get(d_k)
            if r_k and r_k.sleep_hours is not None and r_k.sleep_hours > 0:
                recent_3_sleep.append(float(r_k.sleep_hours))
        if len(recent_3_sleep) >= 2:
            avg_3d = mean(recent_3_sleep)
            if avg_3d < target_sleep - 0.75:
                debt_delta = -round(min(10.0, (target_sleep - 0.75 - avg_3d) * 6.0), 1)
                if debt_delta < 0.0:
                    score += debt_delta
                    factors.append(
                        {
                            "factor": "sleep_debt",
                            "label": "3-Night Sleep Debt",
                            "delta": debt_delta,
                            "detail": f"3-night avg {avg_3d:.1f}h vs {target_sleep:.1f}h goal",
                        }
                    )

        # Optional sleep quality score (0..100 from Intervals.icu / Shortcut)
        row_ss = getattr(row, "sleep_score", None)
        if row_ss is not None:
            ss_delta = 3.0 if row_ss >= 85.0 else (-4.0 if row_ss < 60.0 else 0.0)
            if ss_delta != 0.0:
                score += ss_delta
                factors.append(
                    {
                        "factor": "sleep_score",
                        "label": "Sleep Quality Score",
                        "delta": ss_delta,
                        "detail": f"Score {row_ss:.0f}/100",
                    }
                )

        # ACWR spike penalty (including cross-sport load like Padel)
        acwr_delta = 0.0
        if acwr > 1.30:
            acwr_delta = -round(min(24.0, (acwr - 1.30) * 45.0), 1)
        elif 0.85 <= acwr <= 1.20:
            acwr_delta = 4.0
        score += acwr_delta
        factors.append(
            {
                "factor": "acwr",
                "label": "Training Load Balance",
                "delta": acwr_delta,
                "detail": f"ACWR {acwr:.2f}",
            }
        )

        # Recent soreness carry-over (activities + morning check-ins today & yesterday)
        yday_iso = (cur_day - timedelta(days=1)).isoformat()
        yday_row = existing_rows.get(yday_iso)
        recent_sore = max(
            max_soreness_by_day.get(cur_date, 0),
            max_soreness_by_day.get(yday_iso, 0),
            row.soreness_score or 0,
            (yday_row.soreness_score or 0) if yday_row else 0,
        )
        if recent_sore >= 3:
            sore_delta = -round((recent_sore - 2) * 8.0, 1)
            score += sore_delta
            factors.append(
                {
                    "factor": "soreness",
                    "label": "Leg Soreness",
                    "delta": sore_delta,
                    "detail": f"Soreness {recent_sore}/5",
                }
            )

        # Morning subjective energy score (1..5)
        if row.energy_score is not None:
            energy_delta = 0.0
            if row.energy_score <= 2:
                energy_delta = -round((3 - row.energy_score) * 6.0, 1)
            elif row.energy_score >= 4:
                energy_delta = round((row.energy_score - 3) * 3.0, 1)
            score += energy_delta
            factors.append(
                {
                    "factor": "energy",
                    "label": "Morning Energy",
                    "delta": energy_delta,
                    "detail": f"Energy {row.energy_score}/5",
                }
            )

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
        row._breakdown = factors
        latest_row = row

    db.flush()
    assert latest_row is not None
    return latest_row


def compute_sleep_summary(db: Session, profile: AthleteProfile, days: int = 30) -> dict[str, Any]:
    """Aggregate recent sleep duration, quality score, 3-night sleep debt, HRV & RHR trends."""
    today = date.today()
    today_iso = today.isoformat()
    start_day = today - timedelta(days=max(7, days) - 1)
    start_iso = start_day.isoformat()
    target_h = round(float(getattr(profile, "sleep_target_hours", 7.5) or 7.5), 1)

    rows = (
        db.query(DailyReadiness)
        .filter(DailyReadiness.date >= start_iso, DailyReadiness.date <= today_iso)
        .order_by(DailyReadiness.date.asc())
        .all()
    )
    by_date = {r.date: r for r in rows}

    sleep_rows = [r for r in rows if r.sleep_hours is not None and r.sleep_hours > 0]
    latest_sleep_row = sleep_rows[-1] if sleep_rows else None
    latest_sleep = (
        {
            "date": latest_sleep_row.date,
            "sleep_hours": round(float(latest_sleep_row.sleep_hours), 2),
            "sleep_score": round(float(latest_sleep_row.sleep_score), 1)
            if getattr(latest_sleep_row, "sleep_score", None) is not None
            else None,
            "hrv_ms": latest_sleep_row.hrv_ms,
            "resting_hr": latest_sleep_row.resting_hr,
            "is_today": latest_sleep_row.date == today_iso,
        }
        if latest_sleep_row is not None
        else None
    )

    cutoff_7d = (today - timedelta(days=6)).isoformat()
    cutoff_3d = (today - timedelta(days=2)).isoformat()

    last_7_sleep = [float(r.sleep_hours) for r in sleep_rows if r.date >= cutoff_7d]
    last_3_sleep = [float(r.sleep_hours) for r in sleep_rows if r.date >= cutoff_3d]
    avg_7d_hours = round(mean(last_7_sleep), 2) if last_7_sleep else None
    avg_3d_hours = round(mean(last_3_sleep), 2) if last_3_sleep else None
    debt_3d = round(sum(max(0.0, target_h - h) for h in last_3_sleep), 1) if last_3_sleep else 0.0
    on_target_7d = sum(1 for h in last_7_sleep if h >= target_h - 0.25)

    hrv_rows_7d = [float(r.hrv_ms) for r in rows if r.date >= cutoff_7d and r.hrv_ms is not None and r.hrv_ms > 0]
    rhr_rows_7d = [float(r.resting_hr) for r in rows if r.date >= cutoff_7d and r.resting_hr is not None and r.resting_hr > 0]
    all_hrv = [r for r in rows if r.hrv_ms is not None and r.hrv_ms > 0]
    all_rhr = [r for r in rows if r.resting_hr is not None and r.resting_hr > 0]

    latest_biometrics = {
        "hrv_ms": round(float(all_hrv[-1].hrv_ms), 1) if all_hrv else None,
        "hrv_date": all_hrv[-1].date if all_hrv else None,
        "resting_hr": round(float(all_rhr[-1].resting_hr), 1) if all_rhr else None,
        "rhr_date": all_rhr[-1].date if all_rhr else None,
    }

    series_14d: list[dict[str, Any]] = []
    for back in range(13, -1, -1):
        d_iso = (today - timedelta(days=back)).isoformat()
        r = by_date.get(d_iso)
        series_14d.append(
            {
                "date": d_iso,
                "sleep_hours": r.sleep_hours if r else None,
                "sleep_score": getattr(r, "sleep_score", None) if r else None,
                "hrv_ms": r.hrv_ms if r else None,
                "resting_hr": r.resting_hr if r else None,
                "readiness_score": r.readiness_score if r else None,
            }
        )

    return {
        "target_hours": target_h,
        "latest": latest_sleep,
        "latest_biometrics": latest_biometrics,
        "avg_7d_hours": avg_7d_hours,
        "avg_3d_hours": avg_3d_hours,
        "sleep_debt_3d_hours": debt_3d,
        "nights_logged_7d": len(last_7_sleep),
        "nights_on_target_7d": on_target_7d,
        "avg_7d_hrv": round(mean(hrv_rows_7d), 1) if hrv_rows_7d else None,
        "avg_7d_rhr": round(mean(rhr_rows_7d), 1) if rhr_rows_7d else None,
        "series_14d": series_14d,
    }

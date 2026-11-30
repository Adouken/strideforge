"""Jack Daniels / Gilbert VDOT sports-science, pacing, HR zones, and treadmill math."""

from __future__ import annotations

import math

KM_TO_MI = 1.609344

RACE_DISTANCES_M: dict[str, tuple[str, float]] = {
    "5k": ("5K", 5000.0),
    "10k": ("10K", 10000.0),
    "10m": ("10 Mile", 16093.44),
    "half": ("Half Marathon", 21097.5),
    "marathon": ("Marathon", 42195.0),
}


def vo2_cost(velocity_m_per_min: float) -> float:
    """Oxygen cost (ml/kg/min) for running at `velocity_m_per_min`."""
    v = max(60.0, velocity_m_per_min)
    return -4.60 + 0.182258 * v + 0.000104 * v * v


def pct_vo2_max(duration_min: float) -> float:
    """Sustainable fraction of VO2max for a maximal effort lasting `duration_min`."""
    t = max(1.0, duration_min)
    return 0.8 + 0.1894393 * math.exp(-0.012778 * t) + 0.2989558 * math.exp(-0.1932605 * t)


def vdot_from_performance(distance_m: float, duration_s: float) -> float:
    """Compute Jack Daniels VDOT from a race/time-trial performance (clamped 20..85)."""
    if distance_m <= 0 or duration_s <= 0:
        return 42.0
    t_min = duration_s / 60.0
    v = distance_m / t_min
    raw = vo2_cost(v) / pct_vo2_max(t_min)
    return round(max(20.0, min(85.0, raw)), 2)


def velocity_at_vo2_fraction(vdot: float, fraction: float) -> float:
    """Solve Daniels quadratic for velocity (m/min) at a given VO2max fraction."""
    target_vo2 = max(12.0, vdot * fraction)
    a = 0.000104
    b = 0.182258
    c = -(4.60 + target_vo2)
    disc = max(0.0, b * b - 4.0 * a * c)
    return (-b + math.sqrt(disc)) / (2.0 * a)


def predict_race_time(vdot: float, distance_m: float) -> int:
    """Predict race finish time in integer seconds for `distance_m` given `vdot`."""
    if distance_m <= 0:
        return 0
    clamped = max(20.0, min(85.0, float(vdot)))
    # Upper & lower time bounds in minutes (300 m/min down to 60 m/min)
    low_t = max(1.0, distance_m / 450.0)
    high_t = max(low_t + 1.0, distance_m / 55.0)
    for _ in range(55):
        mid = 0.5 * (low_t + high_t)
        v = distance_m / mid
        implied = vo2_cost(v) / pct_vo2_max(mid)
        if implied > clamped:
            low_t = mid
        else:
            high_t = mid
    return int(round(0.5 * (low_t + high_t) * 60.0))


def race_predictions(vdot: float) -> list[dict[str, object]]:
    """Return predicted finish times and paces across standard race distances."""
    results = []
    for key, (label, dist_m) in RACE_DISTANCES_M.items():
        pred_s = predict_race_time(vdot, dist_m)
        pace_sec_km = int(round(pred_s / (dist_m / 1000.0)))
        results.append(
            {
                "key": key,
                "label": label,
                "distance_m": int(round(dist_m)),
                "predicted_time_s": pred_s,
                "predicted_time_str": format_duration(pred_s),
                "pace_sec_km": pace_sec_km,
            }
        )
    return results


def _pace_from_vo2_frac(vdot: float, frac: float) -> int:
    v_m_per_min = velocity_at_vo2_fraction(vdot, frac)
    sec_per_km = 60000.0 / max(50.0, v_m_per_min)
    return int(round(sec_per_km))


def training_paces(vdot: float) -> dict[str, dict[str, int]]:
    """Return calibrated training pace zones in seconds per km."""
    clamped = max(20.0, min(85.0, float(vdot)))
    hm_pace = int(round(predict_race_time(clamped, 21097.5) / 21.0975))
    mara_pace = int(round(predict_race_time(clamped, 42195.0) / 42.195))

    easy_fast = _pace_from_vo2_frac(clamped, 0.72)
    easy_slow = _pace_from_vo2_frac(clamped, 0.62)
    rec_fast = _pace_from_vo2_frac(clamped, 0.64)
    rec_slow = _pace_from_vo2_frac(clamped, 0.56)

    thr_mid = _pace_from_vo2_frac(clamped, 0.88)
    int_mid = _pace_from_vo2_frac(clamped, 0.975)
    rep_mid = _pace_from_vo2_frac(clamped, 1.06)

    return {
        "recovery": {"fast": rec_fast, "target": (rec_fast + rec_slow) // 2, "slow": rec_slow},
        "easy": {"fast": easy_fast, "target": (easy_fast + easy_slow) // 2, "slow": easy_slow},
        "marathon": {"fast": max(200, mara_pace - 5), "target": mara_pace, "slow": mara_pace + 7},
        "half_marathon": {"fast": max(190, hm_pace - 5), "target": hm_pace, "slow": hm_pace + 6},
        "threshold": {"fast": max(180, thr_mid - 6), "target": thr_mid, "slow": thr_mid + 6},
        "interval": {"fast": max(165, int_mid - 6), "target": int_mid, "slow": int_mid + 6},
        "repetition": {"fast": max(150, rep_mid - 6), "target": rep_mid, "slow": rep_mid + 6},
    }


def hr_zones(max_hr: int, resting_hr: int) -> list[dict[str, object]]:
    """Compute 5-zone Karvonen Heart Rate Reserve zones."""
    mhr = max(130, min(230, int(max_hr)))
    rhr = max(35, min(mhr - 30, int(resting_hr)))
    hrr = mhr - rhr
    bands = [
        (1, "Z1 Recovery", 0.50, 0.60),
        (2, "Z2 Aerobic", 0.60, 0.72),
        (3, "Z3 Tempo", 0.72, 0.82),
        (4, "Z4 Threshold", 0.82, 0.90),
        (5, "Z5 VO2Max", 0.90, 1.00),
    ]
    out = []
    for z, name, lo, hi in bands:
        out.append(
            {
                "zone": z,
                "name": name,
                "min_bpm": int(round(rhr + hrr * lo)),
                "max_bpm": int(round(rhr + hrr * hi)),
            }
        )
    return out


def pace_to_treadmill(sec_per_km: float, incline_pct: float = 1.0) -> dict[str, float]:
    """Convert outdoor pace (sec/km) to equivalent treadmill belt speed & incline."""
    if sec_per_km <= 0:
        return {"kmh": 0.0, "mph": 0.0, "incline_pct": incline_pct}
    base_kmh = 3600.0 / sec_per_km
    # 1.0% incline approximates outdoor wind resistance; extra incline reduces speed ~0.25 km/h per +1%
    extra_incline = max(0.0, incline_pct - 1.0)
    adj_kmh = max(3.5, base_kmh - extra_incline * 0.25)
    return {
        "kmh": round(adj_kmh, 1),
        "mph": round(adj_kmh / KM_TO_MI, 1),
        "incline_pct": round(incline_pct, 1),
    }


def format_pace(sec_per_km: float | None, unit_system: str = "km") -> str:
    """Format sec/km into M:SS/km or M:SS/mi."""
    if not sec_per_km or sec_per_km <= 0:
        return "—"
    sec_per_unit = sec_per_km * KM_TO_MI if unit_system == "mi" else sec_per_km
    total = int(round(sec_per_unit))
    mins, secs = divmod(total, 60)
    suffix = "/mi" if unit_system == "mi" else "/km"
    return f"{mins}:{secs:02d}{suffix}"


def format_duration(seconds: int | float | None) -> str:
    """Format seconds as H:MM:SS or M:SS."""
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"

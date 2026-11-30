"""Unit tests for VDOT sports-science calculations and historical baseline assessment."""

from __future__ import annotations

from datetime import date, timedelta

from app.engines.baseline import assess_baseline
from app.engines.vdot import (
    hr_zones,
    pace_to_treadmill,
    predict_race_time,
    training_paces,
    vdot_from_performance,
)
from app.models import Activity, AthleteProfile, DailyReadiness, new_id


def test_vdot_known_benchmarks_and_roundtrip():
    v5k_20 = vdot_from_performance(5000, 20 * 60)
    assert 49.4 <= v5k_20 <= 50.2

    v5k_25 = vdot_from_performance(5000, 25 * 60)
    assert 38.0 <= v5k_25 <= 38.8

    for dist_m, dur_s in [(5000, 1200), (10000, 2580), (21097.5, 5700), (42195, 12600)]:
        vdot = vdot_from_performance(dist_m, dur_s)
        predicted = predict_race_time(vdot, dist_m)
        assert abs(predicted - dur_s) <= 2


def test_training_paces_ordering_hr_zones_and_treadmill():
    paces = training_paces(48.0)
    assert paces["repetition"]["target"] < paces["interval"]["target"] < paces["threshold"]["target"]
    assert paces["threshold"]["target"] < paces["half_marathon"]["target"] < paces["marathon"]["target"]
    assert paces["marathon"]["target"] < paces["easy"]["target"] < paces["recovery"]["target"]

    zones = hr_zones(192, 52)
    assert len(zones) == 5
    for i in range(4):
        assert zones[i]["max_bpm"] <= zones[i + 1]["min_bpm"] + 1

    tm1 = pace_to_treadmill(300, incline_pct=1.0)
    tm3 = pace_to_treadmill(300, incline_pct=3.0)
    assert tm1["kmh"] == 12.0
    assert abs(tm1["mph"] - 7.5) <= 0.1
    assert tm3["kmh"] < tm1["kmh"]


def test_baseline_assessment_from_apple_health_history(db_session):
    profile = db_session.get(AthleteProfile, "default")
    today = date.today()
    # Seed 4 recent sustained runs
    for days_ago, dist_m, dur_s, hr in [
        (3, 10000, 2700, 168),   # 45:00 10K
        (8, 5000, 1320, 174),    # 22:00 5K
        (14, 14000, 4620, 145),  # Easy long run
        (20, 8000, 2400, 148),
    ]:
        d = (today - timedelta(days=days_ago)).isoformat()
        db_session.add(
            Activity(
                id=new_id("act"),
                external_uid=f"hist-{days_ago}",
                source="apple_health_xml",
                sport_type="running",
                is_running=True,
                name="Morning Run",
                start_time=f"{d}T07:30:00Z",
                local_date=d,
                duration_s=dur_s,
                distance_m=dist_m,
                avg_pace_sec_km=dur_s / (dist_m / 1000.0),
                avg_hr=hr,
                training_load=65.0,
            )
        )
    db_session.add(DailyReadiness(date=today.isoformat(), vo2_max=48.5))
    db_session.commit()

    baseline = assess_baseline(db_session, profile)
    assert baseline["analyzed_runs_90d"] == 4
    assert baseline["estimated_vdot"] >= 43.0
    assert baseline["avg_weekly_km_4w"] >= 9.0
    assert baseline["longest_run_km_4w"] == 14.0
    assert baseline["confidence"] in {"medium", "high"}

"""Tests for Health Auto Export, Apple Health XML, GPX, Intervals.icu, and binary .FIT export."""

from __future__ import annotations

from datetime import date, timedelta
import io
import json
import struct

import httpx
import pytest

from app.engines.importers import (
    ingest_activities_and_metrics,
    parse_apple_health_xml_stream,
    parse_gpx_bytes,
    parse_health_auto_export,
)
from app.engines.intervals_icu import pull_from_intervals, push_planned_workouts_to_intervals
from app.engines.plan_generator import generate_plan_bundle
from app.engines.workout_export import fit_crc16, workout_to_fit_bytes, workout_to_intervals_dsl
from app.models import Activity, AthleteProfile, DailyReadiness


def test_health_auto_export_parsing_and_idempotent_dedup(db_session):
    profile = db_session.get(AthleteProfile, "default")
    today_str = date.today().strftime("%Y-%m-%d")
    payload = {
        "data": {
            "workouts": [
                {
                    "id": "hae-run-uuid-001",
                    "name": "Outdoor Run",
                    "start": f"{today_str} 07:30:00 +0000",
                    "duration": 2700,
                    "distance": {"qty": 10.0, "units": "km"},
                    "activeEnergyBurned": {"qty": 620, "units": "kcal"},
                    "avgHeartRate": {"qty": 156, "units": "bpm"},
                    "heartRateData": [{"qty": 140}, {"qty": 155}, {"qty": 164}],
                    "splits": [
                        {"distance": {"qty": 1.0, "units": "km"}, "duration": 275},
                        {"distance": {"qty": 1.0, "units": "km"}, "duration": 265},
                    ],
                },
                {
                    "id": "hae-padel-uuid-002",
                    "name": "Padel",
                    "start": f"{today_str} 19:00:00 +0000",
                    "duration": 3600,
                    "avgHeartRate": {"qty": 149, "units": "bpm"},
                },
            ],
            "metrics": [
                {"name": "heart_rate_variability", "data": [{"date": f"{today_str} 06:00:00 +0000", "qty": 68.5}]},
                {"name": "resting_heart_rate", "data": [{"date": f"{today_str} 06:00:00 +0000", "qty": 51}]},
                {"name": "sleep_analysis", "data": [{"date": f"{today_str} 06:00:00 +0000", "asleep": 465}]},
                {"name": "vo2_max", "data": [{"date": f"{today_str} 08:20:00 +0000", "qty": 49.2}]},
            ],
        }
    }

    acts, metrics = parse_health_auto_export(payload)
    assert len(acts) == 2
    assert acts[0]["is_running"] is True
    assert acts[0]["distance_m"] == 10000.0
    assert acts[1]["sport_type"] == "padel"
    assert acts[1]["is_running"] is False
    assert metrics[0]["sleep_hours"] == 7.75

    res1 = ingest_activities_and_metrics(db_session, acts, metrics, profile)
    assert res1["activities_created"] == 2
    assert res1["metrics_upserted"] == 1

    # Re-ingest identical payload -> zero duplicate rows
    res2 = ingest_activities_and_metrics(db_session, acts, metrics, profile)
    assert res2["activities_created"] == 0
    assert db_session.query(Activity).count() == 2


def test_apple_health_xml_stream_and_gpx_parsers():
    today_str = date.today().strftime("%Y-%m-%d")
    xml_bytes = f"""<?xml version="1.0" encoding="UTF-8"?>
    <HealthData>
      <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="32.5" durationUnit="min"
               totalDistance="6.5" totalDistanceUnit="km" totalEnergyBurned="410"
               startDate="{today_str} 07:15:00 +0000">
        <WorkoutStatistics type="HKQuantityTypeIdentifierHeartRate" average="151" maximum="172" />
      </Workout>
      <Record type="HKQuantityTypeIdentifierHeartRateVariabilitySDNN" value="71.2" startDate="{today_str} 06:00:00 +0000" />
    </HealthData>""".encode("utf-8")

    acts, metrics = parse_apple_health_xml_stream(io.BytesIO(xml_bytes), lookback_days=30)
    assert len(acts) == 1
    assert acts[0]["distance_m"] == 6500.0
    assert acts[0]["avg_hr"] == 151.0
    assert len(metrics) == 1
    assert metrics[0]["hrv_ms"] == 71.2

    gpx_bytes = f"""<?xml version="1.0" encoding="UTF-8"?>
    <gpx version="1.1" xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">
      <trk><name>Morning Tempo</name><trkseg>
        <trkpt lat="50.9097" lon="-1.4044"><ele>10</ele><time>{today_str}T07:00:00Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>140</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
        <trkpt lat="50.9197" lon="-1.4044"><ele>18</ele><time>{today_str}T07:05:10Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>158</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
        <trkpt lat="50.9297" lon="-1.4044"><ele>15</ele><time>{today_str}T07:10:00Z</time><extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>164</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions></trkpt>
      </trkseg></trk>
    </gpx>""".encode("utf-8")

    gpx_acts = parse_gpx_bytes(gpx_bytes, "tempo.gpx")
    assert len(gpx_acts) == 1
    assert gpx_acts[0]["distance_m"] > 2000.0
    assert gpx_acts[0]["elevation_gain_m"] == 8.0
    assert len(gpx_acts[0]["splits"]) >= 2


def test_fit_binary_export_and_intervals_dsl(db_session):
    profile = db_session.get(AthleteProfile, "default")
    plan, weeks, workouts = generate_plan_bundle(profile, plan_type="race_10k", start_date_str=date.today().isoformat(), weeks=8)
    interval_wo = next(w for w in workouts if w.workout_type == "intervals")
    easy_wo = next(w for w in workouts if w.workout_type in {"easy", "easy_strides"})

    # Check FIT header, signature, size, and valid CRC-16 footer
    fit_bytes = workout_to_fit_bytes(interval_wo, profile)
    assert fit_bytes[0] == 14
    assert fit_bytes[8:12] == b".FIT"
    data_size = struct.unpack_from("<I", fit_bytes, 4)[0]
    assert len(fit_bytes) == 14 + data_size + 2
    expected_hdr_crc = struct.unpack_from("<H", fit_bytes, 12)[0]
    assert fit_crc16(fit_bytes[:12]) == expected_hdr_crc
    expected_file_crc = struct.unpack_from("<H", fit_bytes, len(fit_bytes) - 2)[0]
    assert fit_crc16(fit_bytes[:-2]) == expected_file_crc

    # Intervals DSL syntax respects easy_target_mode
    dsl_int = workout_to_intervals_dsl(interval_wo, profile)
    assert "Warmup" in dsl_int and "Main Set" in dsl_int and "/km Pace" in dsl_int

    profile.easy_target_mode = "hr_zone2"
    dsl_hr = workout_to_intervals_dsl(easy_wo, profile)
    assert "Z2 HR" in dsl_hr


@pytest.mark.anyio
async def test_intervals_icu_push_and_pull_mocked(db_session):
    profile = db_session.get(AthleteProfile, "default")
    profile.intervals_athlete_id = "i999"
    profile.intervals_api_key = "secret-icu-key"
    profile.intervals_auto_sync = True

    monday = date.today() - timedelta(days=date.today().weekday())
    plan, weeks, workouts = generate_plan_bundle(profile, plan_type="race_5k", start_date_str=monday.isoformat(), weeks=6)
    db_session.add(plan)
    db_session.flush()
    db_session.add_all(weeks)
    db_session.flush()
    db_session.add_all(workouts)
    db_session.commit()

    captured_requests: list[tuple[str, str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/events/bulk" in request.url.path:
            body = json.loads(request.content.decode("utf-8"))
            captured_requests.append((request.method, request.url.path, body))
            resp_body = [{"id": 500 + i, "external_id": item["external_id"]} for i, item in enumerate(body)]
            return httpx.Response(200, json=resp_body)
        if request.method == "GET" and request.url.path.endswith("/activities"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "icu-act-77",
                        "type": "Run",
                        "name": "Intervals Sync Run",
                        "start_date_local": f"{date.today().isoformat()}T07:00:00",
                        "moving_time": 1800,
                        "distance": 6000,
                        "average_heartrate": 155,
                    }
                ],
            )
        if request.method == "GET" and request.url.path.endswith("/wellness"):
            return httpx.Response(
                200,
                json=[{"id": date.today().isoformat(), "hrv": 66.0, "restingHR": 53, "sleepSecs": 27000}],
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_client:
        push_res = await push_planned_workouts_to_intervals(db_session, profile, client=mock_client)
        assert push_res["pushed"] >= 1
        assert len(captured_requests) == 1

        pull_res = await pull_from_intervals(db_session, profile, client=mock_client)
        assert pull_res["activities_created"] == 1
        assert db_session.query(DailyReadiness).filter(DailyReadiness.date == date.today().isoformat()).first().hrv_ms == 66.0

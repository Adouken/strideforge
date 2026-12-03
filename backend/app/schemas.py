"""Pydantic v2 request and response schemas for StrideForge."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    passphrase: str


class AuthStatusResponse(BaseModel):
    authenticated: bool


class ProfileSettingsUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=80)
    unit_system: Optional[Literal["km", "mi"]] = None
    max_hr: Optional[int] = Field(default=None, ge=120, le=230)
    resting_hr: Optional[int] = Field(default=None, ge=30, le=110)
    birth_year: Optional[int] = Field(default=None, ge=1925, le=2015)
    current_vdot: Optional[float] = Field(default=None, ge=20.0, le=85.0)
    easy_target_mode: Optional[Literal["pace_cap", "hr_zone2", "open"]] = None
    treadmill_incline_pct: Optional[float] = Field(default=None, ge=0.0, le=15.0)
    strength_equipment: Optional[Literal["bodyweight", "dumbbells", "gym"]] = None
    sleep_target_hours: Optional[float] = Field(default=None, ge=4.0, le=12.0)
    intervals_athlete_id: Optional[str] = Field(default=None, max_length=64)
    intervals_api_key: Optional[str] = Field(default=None, max_length=256)
    intervals_auto_sync: Optional[bool] = None
    intervals_auto_pull_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    intervals_sync_days: Optional[int] = Field(default=None, ge=3, le=42)
    ai_provider: Optional[Literal["gemini", "openai"]] = None
    ai_model: Optional[str] = Field(default=None, max_length=80)


class PlanCreateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    plan_type: Literal[
        "race_5k",
        "race_10k",
        "race_10m",
        "race_half",
        "race_marathon",
        "base_build",
        "maintenance",
        "return_to_running",
        "couch_to_5k",
    ] = "race_10k"
    start_date: Optional[str] = None
    race_date: Optional[str] = None
    weeks: Optional[int] = Field(default=None, ge=4, le=24)
    benchmark_distance_m: Optional[int] = Field(default=None, ge=400, le=50000)
    benchmark_time_s: Optional[int] = Field(default=None, ge=60, le=36000)
    vdot: Optional[float] = Field(default=None, ge=20.0, le=85.0)
    target_time_s: Optional[int] = Field(default=None, ge=600, le=43200)
    days_per_week: int = Field(default=4, ge=2, le=7)
    available_weekdays: list[int] = Field(default_factory=lambda: [0, 1, 3, 5, 6])
    long_run_weekday: int = Field(default=6, ge=0, le=6)
    difficulty: Literal["balanced", "challenging", "intense"] = "balanced"
    volume_progression: Literal["conservative", "steady", "progressive"] = "steady"
    starting_weekly_km: Optional[float] = Field(default=None, ge=5.0, le=180.0)
    terrain: Literal["flat", "rolling", "hilly"] = "flat"
    include_strength: bool = True
    include_mobility: bool = True


class PlanReconfigureRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    race_date: Optional[str] = None
    target_time_s: Optional[int] = Field(default=None, ge=600, le=43200)
    days_per_week: Optional[int] = Field(default=None, ge=2, le=7)
    available_weekdays: Optional[list[int]] = None
    long_run_weekday: Optional[int] = Field(default=None, ge=0, le=6)
    difficulty: Optional[Literal["balanced", "challenging", "intense"]] = None
    volume_progression: Optional[Literal["conservative", "steady", "progressive"]] = None
    terrain: Optional[Literal["flat", "rolling", "hilly"]] = None
    include_strength: Optional[bool] = None
    include_mobility: Optional[bool] = None
    current_vdot: Optional[float] = Field(default=None, ge=20.0, le=85.0)


class WorkoutRescheduleRequest(BaseModel):
    target_date: Optional[str] = None
    allow_swap: bool = True
    mode: Optional[Literal["smart_busy", "swap", "stack", "auto_shuffle"]] = None
    full_week_action: Literal["ask", "drop_easy", "stack"] = "ask"
    include_companion_sessions: bool = False


class WorkoutStatusRequest(BaseModel):
    action: Literal["complete", "skip", "missed", "scheduled", "shift_tomorrow", "rebalance_week"]


class WorkoutTreadmillRequest(BaseModel):
    treadmill_mode: bool


class LifeEventCreateRequest(BaseModel):
    event_type: Literal["holiday_pause", "holiday_reduced", "illness_injury", "b_race"]
    title: str = Field(min_length=1, max_length=120)
    start_date: str
    end_date: Optional[str] = None
    distance_m: Optional[int] = Field(default=None, ge=400, le=50000)
    priority: Literal["B", "C"] = "B"
    notes: str = ""


class ActivityCreateRequest(BaseModel):
    sport_type: str = "running"
    name: str = "Run"
    local_date: Optional[str] = None
    start_time: Optional[str] = None
    distance_km: float = Field(default=0.0, ge=0.0, le=300.0)
    duration_min: float = Field(gt=0.0, le=1440.0)
    avg_hr: Optional[float] = Field(default=None, ge=40.0, le=230.0)
    max_hr: Optional[float] = Field(default=None, ge=40.0, le=235.0)
    elevation_gain_m: Optional[float] = Field(default=None, ge=0.0, le=10000.0)
    is_indoor: bool = False
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    feel: Optional[Literal["great", "good", "ok", "tired", "sore"]] = None
    soreness_score: Optional[int] = Field(default=None, ge=0, le=5)
    shoe_id: Optional[str] = None
    matched_workout_id: Optional[str] = None
    notes: str = ""


class ActivityUpdateRequest(BaseModel):
    name: Optional[str] = None
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    feel: Optional[Literal["great", "good", "ok", "tired", "sore"]] = None
    soreness_score: Optional[int] = Field(default=None, ge=0, le=5)
    shoe_id: Optional[str] = None
    matched_workout_id: Optional[str] = None
    notes: Optional[str] = None
    is_indoor: Optional[bool] = None


class ShoeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    brand: str = ""
    model: str = ""
    initial_km: float = Field(default=0.0, ge=0.0, le=5000.0)
    max_km: float = Field(default=700.0, ge=100.0, le=3000.0)
    is_default: bool = False
    notes: str = ""


class ShoeUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    brand: Optional[str] = None
    model: Optional[str] = None
    initial_km: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    max_km: Optional[float] = Field(default=None, ge=100.0, le=3000.0)
    is_default: Optional[bool] = None
    retired: Optional[bool] = None
    notes: Optional[str] = None


class ShortcutRunRequest(BaseModel):
    distance_km: float = Field(gt=0.0, le=200.0)
    duration_min: float = Field(gt=0.0, le=1000.0)
    avg_hr: Optional[float] = Field(default=None, ge=40.0, le=230.0)
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    feel: Optional[Literal["great", "good", "ok", "tired", "sore"]] = None
    soreness_score: Optional[int] = Field(default=None, ge=0, le=5)
    is_indoor: bool = False
    name: str = "Apple Watch Run"
    notes: str = ""


class IntervalsTestRequest(BaseModel):
    athlete_id: str = "0"
    api_key: str


class CoachChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class StrengthSetInput(BaseModel):
    reps: Optional[int] = Field(default=None, ge=0, le=500)
    weight_kg: Optional[float] = Field(default=None, ge=0.0, le=500.0)
    done: bool = True


class StrengthExerciseLogInput(BaseModel):
    exercise_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=140)
    sets: list[StrengthSetInput] = Field(default_factory=list)


class StrengthSessionCompleteRequest(BaseModel):
    equipment_mode: Literal["bodyweight", "dumbbells", "gym"] = "dumbbells"
    template_key: Optional[str] = Field(default=None, max_length=64)
    duration_min: int = Field(default=25, ge=5, le=240)
    rpe: Optional[int] = Field(default=None, ge=1, le=10)
    exercises: list[StrengthExerciseLogInput] = Field(default_factory=list)
    notes: str = ""


class HealthCheckinRequest(BaseModel):
    date: Optional[str] = None
    hrv_ms: Optional[float] = Field(default=None, ge=5.0, le=300.0)
    resting_hr: Optional[float] = Field(default=None, ge=25.0, le=140.0)
    sleep_hours: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    sleep_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    vo2_max: Optional[float] = Field(default=None, ge=15.0, le=95.0)
    body_weight_kg: Optional[float] = Field(default=None, ge=25.0, le=250.0)
    soreness_score: Optional[int] = Field(default=None, ge=0, le=5)
    energy_score: Optional[int] = Field(default=None, ge=1, le=5)
    notes: Optional[str] = Field(default=None, max_length=1000)


class WidgetNextWorkout(BaseModel):
    id: str
    title: str
    workout_type: str
    date: str
    date_label: str
    dist_label: str
    target_pace_sec: Optional[int] = None


class WidgetSummaryResponse(BaseModel):
    unit_system: str
    plan_name: str
    days_to_race: Optional[int] = None
    predicted_race_label: str = "—"
    weekly_done_dist: float
    weekly_target_dist: float
    readiness_score: float
    readiness_status: str
    acwr: float
    pending_adaptations: int
    next_workout: Optional[WidgetNextWorkout] = None

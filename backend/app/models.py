"""SQLAlchemy 2.0 ORM models for StrideForge."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .crypto import EncryptedFloat, EncryptedInt, EncryptedText


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str = "") -> str:
    token = uuid4().hex[:12]
    return f"{prefix}-{token}" if prefix else token


class Base(DeclarativeBase):
    pass


class AthleteProfile(Base):
    __tablename__ = "athlete_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    name: Mapped[str] = mapped_column(EncryptedText, default="Runner")
    unit_system: Mapped[str] = mapped_column(String(8), default="km")  # km | mi
    max_hr: Mapped[int] = mapped_column(EncryptedInt, default=190)
    resting_hr: Mapped[int] = mapped_column(EncryptedInt, default=56)
    birth_year: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)
    current_vdot: Mapped[float] = mapped_column(Float, default=42.0)
    vdot_source: Mapped[str] = mapped_column(String(32), default="default")
    easy_target_mode: Mapped[str] = mapped_column(String(16), default="pace_cap")  # pace_cap | hr_zone2 | open
    treadmill_incline_pct: Mapped[float] = mapped_column(Float, default=1.0)
    strength_equipment: Mapped[str] = mapped_column(String(24), default="dumbbells")  # bodyweight | dumbbells | gym
    sleep_target_hours: Mapped[float] = mapped_column(Float, default=7.5, server_default="7.5")
    intervals_athlete_id: Mapped[str] = mapped_column(String(64), default="0")
    intervals_api_key: Mapped[str] = mapped_column(EncryptedText, default="")
    intervals_auto_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    intervals_auto_pull_minutes: Mapped[int] = mapped_column(Integer, default=60)
    intervals_sync_days: Mapped[int] = mapped_column(Integer, default=14)
    ai_provider: Mapped[str] = mapped_column(String(24), default="gemini")
    ai_model: Mapped[str] = mapped_column(String(80), default="")
    last_hae_webhook_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_intervals_sync_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_shortcut_sync_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)


class TrainingPlan(Base):
    __tablename__ = "training_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("plan"))
    name: Mapped[str] = mapped_column(String(120))
    plan_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="active")  # active | completed | archived
    start_date: Mapped[str] = mapped_column(String(16))
    end_date: Mapped[str] = mapped_column(String(16))
    race_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    target_distance_m: Mapped[int] = mapped_column(Integer, default=10000)
    target_time_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_vdot: Mapped[float] = mapped_column(Float, default=42.0)
    current_vdot: Mapped[float] = mapped_column(Float, default=42.0)
    predicted_race_time_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    days_per_week: Mapped[int] = mapped_column(Integer, default=4)
    available_weekdays_json: Mapped[str] = mapped_column(Text, default="[0, 1, 3, 5, 6]")
    long_run_weekday: Mapped[int] = mapped_column(Integer, default=6)  # 0=Mon..6=Sun
    difficulty: Mapped[str] = mapped_column(String(24), default="balanced")  # balanced | challenging | intense
    volume_progression: Mapped[str] = mapped_column(String(24), default="steady")  # conservative | steady | progressive
    starting_weekly_km: Mapped[float] = mapped_column(Float, default=25.0)
    peak_weekly_km: Mapped[float] = mapped_column(Float, default=45.0)
    terrain: Mapped[str] = mapped_column(String(24), default="flat")  # flat | rolling | hilly
    include_strength: Mapped[bool] = mapped_column(Boolean, default=True)
    include_mobility: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)

    weeks: Mapped[list["PlanWeek"]] = relationship(
        "PlanWeek", back_populates="plan", cascade="all, delete-orphan", order_by="PlanWeek.week_number"
    )
    workouts: Mapped[list["PlannedWorkout"]] = relationship(
        "PlannedWorkout", back_populates="plan", cascade="all, delete-orphan", order_by="PlannedWorkout.scheduled_date"
    )
    life_events: Mapped[list["PlanLifeEvent"]] = relationship(
        "PlanLifeEvent", back_populates="plan", cascade="all, delete-orphan", order_by="PlanLifeEvent.start_date"
    )


class PlanWeek(Base):
    __tablename__ = "plan_weeks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("wk"))
    plan_id: Mapped[str] = mapped_column(String(64), ForeignKey("training_plans.id", ondelete="CASCADE"), index=True)
    week_number: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[str] = mapped_column(String(16))
    end_date: Mapped[str] = mapped_column(String(16))
    phase: Mapped[str] = mapped_column(String(24), default="build")  # base | build | deload | peak | taper | race | recovery
    target_volume_km: Mapped[float] = mapped_column(Float, default=0.0)
    is_deload: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")

    plan: Mapped["TrainingPlan"] = relationship("TrainingPlan", back_populates="weeks")
    workouts: Mapped[list["PlannedWorkout"]] = relationship("PlannedWorkout", back_populates="week")


class PlannedWorkout(Base):
    __tablename__ = "planned_workouts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("wo"))
    plan_id: Mapped[str] = mapped_column(String(64), ForeignKey("training_plans.id", ondelete="CASCADE"), index=True)
    week_id: Mapped[str] = mapped_column(String(64), ForeignKey("plan_weeks.id", ondelete="CASCADE"), index=True)
    scheduled_date: Mapped[str] = mapped_column(String(16), index=True)
    category: Mapped[str] = mapped_column(String(24), default="run")  # run | strength | mobility | race
    workout_type: Mapped[str] = mapped_column(String(32), default="easy")
    title: Mapped[str] = mapped_column(String(120))
    subtitle: Mapped[str] = mapped_column(String(180), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    planned_distance_km: Mapped[float] = mapped_column(Float, default=0.0)
    planned_duration_min: Mapped[int] = mapped_column(Integer, default=0)
    target_pace_sec_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_pace_fast_sec_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_pace_slow_sec_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_quality_session: Mapped[bool] = mapped_column(Boolean, default=False)
    treadmill_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    steps_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(24), default="scheduled")  # scheduled | completed | skipped | missed | rescheduled
    matched_activity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intervals_event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intervals_external_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    intervals_synced_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)

    plan: Mapped["TrainingPlan"] = relationship("TrainingPlan", back_populates="workouts")
    week: Mapped["PlanWeek"] = relationship("PlanWeek", back_populates="workouts")


class PlanLifeEvent(Base):
    __tablename__ = "plan_life_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("evt"))
    plan_id: Mapped[str] = mapped_column(String(64), ForeignKey("training_plans.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(32))  # holiday_pause | holiday_reduced | illness_injury | b_race
    title: Mapped[str] = mapped_column(EncryptedText)
    start_date: Mapped[str] = mapped_column(String(16))
    end_date: Mapped[str] = mapped_column(String(16))
    distance_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[str] = mapped_column(String(16), default="B")
    notes: Mapped[str] = mapped_column(EncryptedText, default="")
    applied: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)

    plan: Mapped["TrainingPlan"] = relationship("TrainingPlan", back_populates="life_events")


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("act"))
    external_uid: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(32), default="manual")
    sport_type: Mapped[str] = mapped_column(String(32), default="running")
    is_running: Mapped[bool] = mapped_column(Boolean, default=True)
    is_indoor: Mapped[bool] = mapped_column(Boolean, default=False)
    name: Mapped[str] = mapped_column(EncryptedText, default="Run")
    start_time: Mapped[str] = mapped_column(String(64))
    local_date: Mapped[str] = mapped_column(String(16), index=True)
    duration_s: Mapped[int] = mapped_column(EncryptedInt, default=0)
    distance_m: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    avg_pace_sec_km: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    avg_hr: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    max_hr: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    active_kcal: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    elevation_gain_m: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    avg_cadence: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    splits_json: Mapped[str] = mapped_column(EncryptedText, default="[]")
    laps_json: Mapped[str] = mapped_column(EncryptedText, default="[]", server_default="[]")
    hr_series_json: Mapped[str] = mapped_column(EncryptedText, default="[]")
    training_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    rpe: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)
    feel: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)  # great | good | ok | tired | sore
    soreness_score: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)  # 0..5
    notes: Mapped[str] = mapped_column(EncryptedText, default="")
    shoe_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matched_workout_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    compliance_score: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    pace_delta_pct: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    ai_debrief: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)


class DailyReadiness(Base):
    __tablename__ = "daily_readiness"

    date: Mapped[str] = mapped_column(String(16), primary_key=True)
    hrv_ms: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    resting_hr: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    sleep_hours: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    sleep_score: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    vo2_max: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    body_weight_kg: Mapped[float | None] = mapped_column(EncryptedFloat, nullable=True)
    running_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    cross_sport_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    total_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    acute_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    chronic_load: Mapped[float] = mapped_column(EncryptedFloat, default=0.0)
    acwr: Mapped[float] = mapped_column(EncryptedFloat, default=1.0)
    readiness_score: Mapped[float] = mapped_column(EncryptedFloat, default=75.0)
    readiness_status: Mapped[str] = mapped_column(EncryptedText, default="good")
    soreness_score: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)
    energy_score: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)
    notes: Mapped[str] = mapped_column(EncryptedText, default="", server_default="")
    source: Mapped[str] = mapped_column(String(32), default="computed")
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)


class AdaptationProposal(Base):
    __tablename__ = "adaptation_proposals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("prop"))
    plan_id: Mapped[str] = mapped_column(String(64), index=True)
    proposal_type: Mapped[str] = mapped_column(String(32))  # pace_upgrade | pace_downgrade | fatigue_adjust | missed_run_rebalance | ai_tweak
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)  # pending | accepted | dismissed
    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(Text)
    rationale_json: Mapped[str] = mapped_column(Text, default="{}")
    changes_json: Mapped[str] = mapped_column(Text, default="{}")
    old_vdot: Mapped[float | None] = mapped_column(Float, nullable=True)
    new_vdot: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)
    resolved_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Shoe(Base):
    __tablename__ = "shoes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("shoe"))
    name: Mapped[str] = mapped_column(String(100))
    brand: Mapped[str] = mapped_column(String(60), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    initial_km: Mapped[float] = mapped_column(Float, default=0.0)
    logged_km: Mapped[float] = mapped_column(Float, default=0.0)
    max_km: Mapped[float] = mapped_column(Float, default=700.0)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    retired: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)


class StrengthLog(Base):
    __tablename__ = "strength_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("slog"))
    planned_workout_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    activity_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    local_date: Mapped[str] = mapped_column(String(16), index=True)
    category: Mapped[str] = mapped_column(String(24), default="strength")  # strength | mobility
    equipment_mode: Mapped[str] = mapped_column(String(24), default="dumbbells")
    template_key: Mapped[str] = mapped_column(String(64), default="single_leg_stability")
    duration_min: Mapped[int] = mapped_column(EncryptedInt, default=25)
    rpe: Mapped[int | None] = mapped_column(EncryptedInt, nullable=True)
    exercises_json: Mapped[str] = mapped_column(EncryptedText, default="[]")
    notes: Mapped[str] = mapped_column(EncryptedText, default="")
    created_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(String(64), default=utc_now_iso)

"""Optional LLM Coach (Gemini / OpenAI) for post-run debriefs & validated 1-tap plan tweaks."""

from __future__ import annotations

from datetime import date, timedelta
import json
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Activity, AdaptationProposal, AthleteProfile, DailyReadiness, PlannedWorkout, TrainingPlan, new_id, utc_now_iso
from .vdot import format_duration, format_pace


async def _call_llm(system_prompt: str, user_prompt: str, profile: AthleteProfile, json_mode: bool = False) -> str | None:
    settings = get_settings()
    provider = (profile.ai_provider or settings.ai_provider or "gemini").lower()
    if provider == "openai" and settings.openai_api_key:
        model = profile.ai_model or settings.ai_model or "gpt-4o-mini"
        headers = {"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"}
        body: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.3,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=body)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

    if settings.gemini_api_key:
        model = profile.ai_model or settings.ai_model or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.3},
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, params={"key": settings.gemini_api_key}, json=payload)
            resp.raise_for_status()
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    return None


async def generate_activity_debrief(
    db: Session,
    activity: Activity,
    profile: AthleteProfile,
) -> dict[str, Any]:
    """Generate a concise natural-language post-run coaching debrief (or deterministic fallback)."""
    settings = get_settings()
    wo = db.get(PlannedWorkout, activity.matched_workout_id) if activity.matched_workout_id else None
    readiness = db.get(DailyReadiness, activity.local_date)

    dist_km = round(activity.distance_m / 1000.0, 2)
    pace_str = format_pace(activity.avg_pace_sec_km, profile.unit_system)
    dur_str = format_duration(activity.duration_s)

    if not settings.ai_enabled:
        delta_txt = ""
        if activity.pace_delta_pct is not None:
            direction = "faster than" if activity.pace_delta_pct < 0 else "slower than"
            delta_txt = f" ({abs(activity.pace_delta_pct):.1f}% {direction} target)"
        hr_txt = f" at {activity.avg_hr:.0f} bpm average HR" if activity.avg_hr else ""
        rdy_txt = f" Readiness on the day was {readiness.readiness_score:.0f}/100 (ACWR {readiness.acwr:.2f})." if readiness else ""
        text = (
            f"Completed {dist_km:.2f} km in {dur_str} ({pace_str}{delta_txt}){hr_txt}."
            + (f" Matched to '{wo.title}' ({activity.compliance_score:.0f}% compliance)." if wo and activity.compliance_score else "")
            + rdy_txt
        )
        activity.ai_debrief = text
        activity.updated_at = utc_now_iso()
        db.commit()
        return {"enabled": False, "debrief": text}

    sys_p = (
        "You are an expert distance running coach. Write a crisp 3-sentence post-run debrief grounded strictly "
        "in the supplied numbers: 1) execution vs target, 2) physiological load/HR signal, 3) next recovery cue."
    )
    usr_p = json.dumps(
        {
            "activity": {
                "name": activity.name,
                "date": activity.local_date,
                "distance_km": dist_km,
                "duration": dur_str,
                "avg_pace": pace_str,
                "avg_hr": activity.avg_hr,
                "rpe": activity.rpe,
                "feel": activity.feel,
                "compliance_score": activity.compliance_score,
                "pace_delta_pct": activity.pace_delta_pct,
            },
            "planned_workout": {"title": wo.title, "type": wo.workout_type} if wo else None,
            "readiness": {"score": readiness.readiness_score, "acwr": readiness.acwr, "cross_sport_load": readiness.cross_sport_load} if readiness else None,
        }
    )
    try:
        reply = await _call_llm(sys_p, usr_p, profile, json_mode=False)
    except Exception:
        reply = None

    if not reply:
        return await generate_activity_debrief_fallback(db, activity, wo, readiness, profile)

    activity.ai_debrief = reply.strip()
    activity.updated_at = utc_now_iso()
    db.commit()
    return {"enabled": True, "debrief": activity.ai_debrief}


async def generate_activity_debrief_fallback(db, activity, wo, readiness, profile):
    dist_km = round(activity.distance_m / 1000.0, 2)
    pace_str = format_pace(activity.avg_pace_sec_km, profile.unit_system)
    text = f"Logged {dist_km:.2f} km @ {pace_str} ({format_duration(activity.duration_s)})."
    activity.ai_debrief = text
    activity.updated_at = utc_now_iso()
    db.commit()
    return {"enabled": False, "debrief": text}


async def propose_chat_tweak(
    db: Session,
    message: str,
    profile: AthleteProfile,
) -> dict[str, Any]:
    """Respond to athlete question and optionally emit a validated 1-tap AdaptationProposal."""
    settings = get_settings()
    plan = db.query(TrainingPlan).filter(TrainingPlan.status == "active").first()
    today_iso = date.today().isoformat()
    next_7_iso = (date.today() + timedelta(days=7)).isoformat()

    upcoming = (
        db.query(PlannedWorkout)
        .filter(
            PlannedWorkout.plan_id == plan.id,
            PlannedWorkout.scheduled_date >= today_iso,
            PlannedWorkout.scheduled_date <= next_7_iso,
            PlannedWorkout.status == "scheduled",
        )
        .order_by(PlannedWorkout.scheduled_date.asc())
        .all()
        if plan
        else []
    )
    latest_r = db.query(DailyReadiness).order_by(DailyReadiness.date.desc()).first()

    if not settings.ai_enabled:
        return {
            "enabled": False,
            "reply": (
                "AI Coach API keys are not configured in .env (GEMINI_API_KEY or OPENAI_API_KEY). "
                "Your deterministic coaching engine still handles all Pace Insights, ACWR guardrails, and plan adjustments automatically!"
            ),
            "proposal": None,
        }

    sys_p = (
        "You are StrideForge Coach. Reply helpfully and concisely in JSON with keys: "
        '{"reply": string, "action": "none"|"swap_to_easy"|"reduce_week", '
        '"workout_id": string|null, "title": string, "summary": string}. '
        "Only propose swap_to_easy (picking a workout_id from upcoming_workouts) or reduce_week if the athlete asks to ease off, feels sore/tired, or needs recovery."
    )
    ctx = {
        "athlete_message": message,
        "readiness": {"score": latest_r.readiness_score, "acwr": latest_r.acwr} if latest_r else None,
        "upcoming_workouts": [
            {"id": w.id, "date": w.scheduled_date, "title": w.title, "is_quality": w.is_quality_session, "km": w.planned_distance_km}
            for w in upcoming
        ],
    }

    try:
        raw = await _call_llm(sys_p, json.dumps(ctx), profile, json_mode=True)
        parsed = json.loads(raw or "{}")
    except Exception as exc:
        return {"enabled": True, "reply": f"AI Coach request failed: {exc}", "proposal": None}

    reply = str(parsed.get("reply") or "Here is my recommendation based on your current training load.")
    action = str(parsed.get("action") or "none")
    proposal_out = None

    if plan and action in {"swap_to_easy", "reduce_week"}:
        changes: dict[str, Any] = {}
        if action == "swap_to_easy":
            target_id = parsed.get("workout_id")
            wo = next((w for w in upcoming if w.id == target_id), next((w for w in upcoming if w.is_quality_session), None))
            if wo:
                changes = {"action": "swap_to_easy", "workout_id": wo.id, "distance_scale": 0.75}
        elif action == "reduce_week":
            changes = {"action": "reduce_week", "volume_scale": 0.80}

        if changes:
            prop = AdaptationProposal(
                id=new_id("prop"),
                plan_id=plan.id,
                proposal_type="ai_tweak",
                status="pending",
                title=str(parsed.get("title") or "Coach Suggested Adjustment")[:150],
                summary=str(parsed.get("summary") or reply),
                rationale_json=json.dumps({"evidence": [f"Requested: {message[:120]}"]}),
                changes_json=json.dumps(changes),
                created_at=utc_now_iso(),
            )
            db.add(prop)
            db.commit()
            proposal_out = {
                "id": prop.id,
                "proposal_type": prop.proposal_type,
                "status": prop.status,
                "title": prop.title,
                "summary": prop.summary,
            }

    return {"enabled": True, "reply": reply, "proposal": proposal_out}

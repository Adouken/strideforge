"""Adaptive coaching proposals & optional AI coach endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..database import get_db
from ..engines.adaptation import accept_proposal, dismiss_proposal, evaluate_adaptations
from ..engines.ai_coach import generate_activity_debrief, propose_chat_tweak
from ..engines.intervals_icu import push_planned_workouts_to_intervals
from ..models import Activity, AdaptationProposal
from ..schemas import CoachChatRequest
from . import get_profile, serialize_proposal

router = APIRouter(prefix="/api/v1", tags=["adaptations"], dependencies=[Depends(require_auth)])


@router.get("/adaptations")
def list_adaptations(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.query(AdaptationProposal).order_by(AdaptationProposal.created_at.desc()).limit(40).all()
    return [serialize_proposal(p) for p in rows]


@router.post("/adaptations/evaluate")
def run_adaptation_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    created = evaluate_adaptations(db, profile)
    db.commit()
    return {"created": len(created), "proposals": [serialize_proposal(p) for p in created]}


@router.post("/adaptations/{proposal_id}/accept")
async def accept_adaptation_endpoint(proposal_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    prop = db.get(AdaptationProposal, proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Proposal not found")
    profile = get_profile(db)
    result = accept_proposal(db, prop, profile)
    db.commit()

    if result.get("intervals_sync_recommended"):
        try:
            await push_planned_workouts_to_intervals(db, profile)
            result["intervals_synced"] = True
        except Exception:
            result["intervals_synced"] = False

    return result


@router.post("/adaptations/{proposal_id}/dismiss")
def dismiss_adaptation_endpoint(proposal_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    prop = db.get(AdaptationProposal, proposal_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Proposal not found")
    dismiss_proposal(db, prop)
    db.commit()
    return serialize_proposal(prop)


@router.post("/coach/debrief/{activity_id}")
async def coach_debrief(activity_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    act = db.get(Activity, activity_id)
    if not act:
        raise HTTPException(status_code=404, detail="Activity not found")
    profile = get_profile(db)
    return await generate_activity_debrief(db, act, profile)


@router.post("/coach/chat")
async def coach_chat(payload: CoachChatRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = get_profile(db)
    return await propose_chat_tweak(db, payload.message, profile)

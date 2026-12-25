from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    AgentRun,
    CallTranscript,
    FollowUp,
    HumanHandover,
    Lead,
    LeadAnalysis,
    VoiceCall,
)
from app.events.publisher import publish
from app.schemas.settings import WorkspaceSettings

ACTIONS = {
    "missing_phone": "Reply by email and ask for a phone number and permission to call",
    "no_consent": "Reply by email, or ask for permission before calling",
    "opted_out": "Do not call. Reply by email only if the customer writes again",
    "recently_called": "Read the last call before contacting the customer again",
    "demo_lead": "Demo lead: no real customer to contact",
    "wants_human": "Call the customer personally",
    "strong_interest": "Call the customer while interest is high",
    "callback": "Call back at the time the customer asked for",
    "complaint": "Contact the customer personally about their concern",
    "unanswered": "Answer the customer's open question",
    "call_failed": "Try another channel. Automated calls did not get through",
    "call_unknown": "Check the call in the Sarvam dashboard before contacting the customer",
    "review": "Read the enquiry and decide how to respond",
    "ai_failed": "Read the enquiry. The automatic analysis did not finish",
}


async def create_handover(db: AsyncSession, run: AgentRun, lead: Lead, ws: WorkspaceSettings, code: str, reason: str,
                          call: VoiceCall | None = None, action: str | None = None) -> HumanHandover:
    """One handover per run: calling this again returns the first."""
    existing = await db.scalar(select(HumanHandover).where(HumanHandover.run_id == run.id))
    if existing:
        return existing
    analysis = await db.scalar(select(LeadAnalysis).where(LeadAnalysis.lead_id == lead.id)
                               .order_by(LeadAnalysis.created_at.desc()).limit(1))
    call = call or await db.scalar(select(VoiceCall).where(VoiceCall.run_id == run.id)
                                   .order_by(VoiceCall.created_at.desc()).limit(1))
    transcript = await db.scalar(select(CallTranscript).where(CallTranscript.call_id == call.id)) if call else None
    context: dict[str, Any] = {
        "customer": {"name": lead.name, "email": lead.email, "phone": lead.phone, "location": lead.location,
                     "budget": lead.budget, "service": lead.service, "preferred_time": lead.preferred_contact_time},
        "enquiry": lead.enquiry, "temperature": lead.temperature, "summary": lead.summary,
        "missing_information": analysis.missing_information if analysis else [],
        "call": {"status": call.status, "outcome": call.outcome, "summary": call.outcome_summary,
                 "error": call.error} if call else None,
        "transcript": transcript.turns if transcript else None,
    }
    row = HumanHandover(workspace_id=lead.workspace_id, lead_id=lead.id, run_id=run.id, call_id=call.id if call else None,
                        reason_code=code, reason=reason, context=context, assigned_to=lead.owner_id,
                        recommended_action=action or ACTIONS.get(code, ACTIONS["review"]),
                        due_at=datetime.now(UTC) + timedelta(hours=ws.handover_hours))
    db.add(row)
    lead.status = "human_follow_up"
    lead.next_action = row.recommended_action
    await db.flush()
    await publish(db, lead.workspace_id, "handover.created", f"Handed to your team: {reason}", run_id=run.id,
                  lead_id=lead.id, result={"handover_id": str(row.id), "reason": code})
    return row


async def create_follow_up(db: AsyncSession, lead: Lead, title: str, due_at: datetime, note: str = "",
                           assignee_id: uuid.UUID | None = None, created_by: uuid.UUID | None = None,
                           run_id: uuid.UUID | None = None) -> FollowUp:
    row = FollowUp(workspace_id=lead.workspace_id, lead_id=lead.id, title=title[:200], note=note, due_at=due_at,
                   assignee_id=assignee_id or lead.owner_id, created_by=created_by)
    db.add(row)
    lead.next_action = title[:300]
    await db.flush()
    await publish(db, lead.workspace_id, "followup.created", f"Follow-up scheduled: {title[:200]}", run_id=run_id,
                  lead_id=lead.id, result={"follow_up_id": str(row.id), "due_at": due_at.isoformat()})
    return row

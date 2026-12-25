from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, exists, func, or_, select

from app.api import serializers as out
from app.api.periods import local_now, starts
from app.core.permissions import Agent, Viewer
from app.database.models import (
    ACTIVE_CALLS,
    AgentEvent,
    AgentRun,
    CallStatus,
    EmailMessage,
    Enquiry,
    FollowUp,
    HumanHandover,
    Lead,
    LeadAnalysis,
    RunState,
    Suppression,
    VoiceCall,
)
from app.events.publisher import lock_workspace, publish, serialize_event
from app.services import jobs
from app.services.human_handover.service import create_follow_up
from app.services.lead_intake.service import (
    find_duplicate,
    latest_consent,
    normalize_email,
    normalize_phone,
    record_consent,
)
from app.services.orchestration.engine import suppress
from app.services.orchestration.steps import initial_steps, set_step
from app.services.voice.eligibility import is_suppressed

router = APIRouter(prefix="/leads", tags=["leads"])
Filter = Literal["all", "hot", "warm", "cold", "needs_review", "awaiting_call", "call_completed", "human_follow_up",
                 "qualified", "called", "won"]
AWAITING = [RunState.CHECKING_CALL_ELIGIBILITY, RunState.WAITING_FOR_CONFIGURATION, RunState.WAITING_FOR_APPROVAL,
            RunState.CALL_QUEUED, RunState.CALL_INITIATING, RunState.CALL_IN_PROGRESS]



def matches(filter: Filter) -> list[ColumnElement[bool]]:
    """Shared with the dashboard, so a figure there and the list it opens always agree."""
    if filter in ("hot", "warm", "cold", "needs_review"):
        return [Lead.temperature == filter.upper()]
    if filter == "qualified":
        return [Lead.temperature.in_(["HOT", "WARM"])]
    if filter == "awaiting_call":
        return [exists().where(AgentRun.lead_id == Lead.id, AgentRun.state.in_(AWAITING))]
    if filter == "called":
        return [exists().where(VoiceCall.lead_id == Lead.id, VoiceCall.initiated_at.is_not(None))]
    if filter == "call_completed":
        return [exists().where(VoiceCall.lead_id == Lead.id, VoiceCall.status == CallStatus.COMPLETED)]
    if filter in ("human_follow_up", "won"):
        return [Lead.status == filter]
    return []


class LeadPatch(BaseModel):
    name: str | None = Field(None, max_length=160)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=30)
    budget: str | None = Field(None, max_length=120)
    location: str | None = Field(None, max_length=200)
    status: Literal["new", "qualified", "contacted", "human_follow_up", "won", "lost", "closed"] | None = None
    owner_id: uuid.UUID | None = None


class ConsentIn(BaseModel):
    note: str = Field(min_length=5, max_length=500, description="How and when the customer agreed")


class FollowUpIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    note: str = Field("", max_length=2000)
    due_at: datetime
    assignee_id: uuid.UUID | None = None


@router.get("")
async def list_leads(ctx: Viewer, filter: Filter = "all", q: str = Query("", max_length=100),
                     days: int | None = Query(None, ge=1, le=90, description="Leads that arrived in the last N days"),
                     day: date | None = Query(None, description="Leads with an enquiry on this day"),
                     limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    where: list[Any] = [Lead.workspace_id == ctx.ws_id, Lead.deleted_at.is_(None), *matches(filter)]
    now = local_now(ctx)
    if days:
        where.append(Lead.created_at >= starts(now, days))
    if day:
        where.append(exists().where(Enquiry.lead_id == Lead.id, func.date(func.timezone(str(now.tzinfo), Enquiry.created_at)) == day))
    if q:
        like = f"%{q}%"
        where.append(or_(Lead.name.ilike(like), Lead.email.ilike(like), Lead.phone.ilike(like), Lead.enquiry.ilike(like)))
    call_status = (select(VoiceCall.status).where(VoiceCall.lead_id == Lead.id).order_by(VoiceCall.created_at.desc())
                   .limit(1).correlate(Lead).scalar_subquery())
    run_state = (select(AgentRun.state).where(AgentRun.lead_id == Lead.id).order_by(AgentRun.created_at.desc())
                 .limit(1).correlate(Lead).scalar_subquery())
    rows = await ctx.db.execute(select(Lead, call_status, run_state).where(*where)
                                .order_by(Lead.created_at.desc()).limit(limit).offset(offset))
    total = await ctx.db.scalar(select(func.count()).select_from(Lead).where(*where))
    return {"items": [out.lead(x, call_status=c, run_state=r) for x, c, r in rows], "total": total}


@router.get("/{lead_id}")
async def get_lead(lead_id: uuid.UUID, ctx: Viewer):
    db, lead = ctx.db, await ctx.get(Lead, lead_id)

    async def rows(model: Any, order: Any, limit: int = 50) -> Any:
        return (await db.scalars(select(model).where(model.lead_id == lead.id).order_by(order).limit(limit))).all()

    consent = await latest_consent(db, lead)
    analyses = await rows(LeadAnalysis, LeadAnalysis.created_at.desc(), 1)
    return {
        **out.lead(lead),
        "consent": {"granted": consent.granted, "method": consent.method, "wording": consent.wording,
                    "created_at": out.iso(consent.created_at)} if consent else None,
        "opted_out": bool(lead.phone and await is_suppressed(db, ctx.ws_id, lead.phone)),
        "analysis": out.analysis(analyses[0]) if analyses else None,
        "enquiries": [{"id": str(e.id), "source": e.source, "message": e.message, "payload": e.payload,
                       "email_id": out.sid(e.email_message_id), "created_at": out.iso(e.created_at)}
                      for e in await rows(Enquiry, Enquiry.created_at.desc())],
        "emails": [out.email(e) for e in await rows(EmailMessage, EmailMessage.received_at.desc())],
        "runs": [out.run(r, lead) for r in await rows(AgentRun, AgentRun.created_at.desc(), 10)],
        "events": [serialize_event(e) for e in await rows(AgentEvent, AgentEvent.id.desc(), 100)],
        "calls": [out.call(c, lead) for c in await rows(VoiceCall, VoiceCall.created_at.desc())],
        "follow_ups": [out.follow_up(f, lead) for f in await rows(FollowUp, FollowUp.due_at)],
        "handovers": [out.handover(h, lead) for h in await rows(HumanHandover, HumanHandover.created_at.desc())],
    }


@router.patch("/{lead_id}")
async def patch_lead(lead_id: uuid.UUID, body: LeadPatch, ctx: Agent):
    await lock_workspace(ctx.db, ctx.ws_id)
    lead = await ctx.get(Lead, lead_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    for key, normalize in (("phone", normalize_phone), ("email", normalize_email)):
        if changes.get(key):
            value = normalize(changes[key])
            if not value:
                raise HTTPException(422, f"Enter a valid {key}.")
            other = await find_duplicate(ctx.db, ctx.ws_id, *((value, None) if key == "email" else (None, value)))
            if other and other.id != lead.id:
                raise HTTPException(409, f"{other.public_id} already uses this {key}.")
            changes[key] = value
    if "owner_id" in changes:
        await ctx.member(changes["owner_id"])
    if "status" in changes and changes["status"] is None:
        del changes["status"]
    for key, value in changes.items():
        setattr(lead, key, value)
    ctx.audit("lead.updated", lead.id, fields=sorted(changes))
    await ctx.db.commit()
    return out.lead(lead)


@router.delete("/{lead_id}", status_code=204)
async def delete_lead(lead_id: uuid.UUID, ctx: Agent):
    await lock_workspace(ctx.db, ctx.ws_id)
    lead = await ctx.get(Lead, lead_id, lock=True)
    if await ctx.db.scalar(select(AgentRun.id).where(AgentRun.lead_id == lead.id, AgentRun.finished_at.is_(None)).limit(1)):
        raise HTTPException(409, "Cancel this lead's active workflow first.")
    lead.deleted_at = datetime.now(UTC)
    ctx.audit("lead.deleted", lead.id)
    await ctx.db.commit()


@router.post("/{lead_id}/consent", status_code=201)
async def add_consent(lead_id: uuid.UUID, body: ConsentIn, ctx: Agent):
    lead = await ctx.get(Lead, lead_id)
    if not lead.phone:
        raise HTTPException(409, "Add a phone number first.")
    await record_consent(ctx.db, lead, lead.phone, True, "recorded_by_team", body.note, recorded_by=ctx.user.id)
    ctx.audit("consent.recorded", lead.id)
    await publish(ctx.db, ctx.ws_id, "consent.recorded", f"Call consent recorded by {ctx.user.full_name}", lead_id=lead.id)
    await ctx.db.commit()
    return {"ok": True}


@router.post("/{lead_id}/opt-out")
async def opt_out(lead_id: uuid.UUID, ctx: Agent):
    lead = await ctx.get(Lead, lead_id)
    if not lead.phone:
        raise HTTPException(409, "This lead has no phone number.")
    await suppress(ctx.db, ctx.ws_id, lead.phone, f"Added by {ctx.user.full_name}")
    ctx.audit("lead.opted_out", lead.id)
    await publish(ctx.db, ctx.ws_id, "customer.opted_out", "Number added to the opt-out list", lead_id=lead.id)
    await ctx.db.commit()
    return {"ok": True}


@router.post("/{lead_id}/call", status_code=202)
async def request_call(lead_id: uuid.UUID, ctx: Agent):
    """A person asks for an AI call. Consent, opt-out, calling hours and every other check still apply."""
    await lock_workspace(ctx.db, ctx.ws_id)
    lead = await ctx.get(Lead, lead_id, lock=True)
    busy = await ctx.db.scalar(select(func.count()).select_from(AgentRun).where(
        AgentRun.lead_id == lead.id, AgentRun.finished_at.is_(None)))
    active = await ctx.db.scalar(select(func.count()).select_from(VoiceCall).where(
        VoiceCall.lead_id == lead.id, VoiceCall.status.in_(ACTIVE_CALLS)))
    if busy or active:
        raise HTTPException(409, "This lead already has an active workflow.")
    if lead.phone and await ctx.db.scalar(select(Suppression.id).where(
            Suppression.workspace_id == ctx.ws_id, Suppression.phone == lead.phone)):
        raise HTTPException(409, "This customer opted out of calls.")
    steps = initial_steps()
    for key in ("intake", "extract", "analyse", "classify", "brief"):
        steps[key] = {"status": "skipped", "detail": "Already done for this lead"}
    run = AgentRun(workspace_id=ctx.ws_id, lead_id=lead.id, source="manual", title="Call requested", steps=steps, data={},
                   state=RunState.CHECKING_CALL_ELIGIBILITY, approved=True)
    ctx.db.add(run)
    await ctx.db.flush()
    await set_step(ctx.db, run, "received", "completed", f"Call requested by {ctx.user.full_name}", type="call.requested_by_user")
    await jobs.enqueue_run(ctx.db, run.id, ctx.ws_id)
    ctx.audit("lead.call_requested", lead.id)
    await ctx.db.commit()
    return {"run_id": str(run.id)}


@router.post("/{lead_id}/follow-ups", status_code=201)
async def add_follow_up(lead_id: uuid.UUID, body: FollowUpIn, ctx: Agent):
    if body.due_at.tzinfo is None:
        raise HTTPException(422, "The due date needs a time zone.")
    lead = await ctx.get(Lead, lead_id)
    row = await create_follow_up(ctx.db, lead, body.title, body.due_at, body.note, await ctx.member(body.assignee_id), ctx.user.id)
    await ctx.db.commit()
    return out.follow_up(row, lead)

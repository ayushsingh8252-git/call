"""Workflow runs: watch, pause, resume, cancel, approve, retry."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api import serializers as out
from app.core.permissions import Agent, Ctx, Viewer
from app.database.models import (
    TERMINAL_STATES,
    AgentEvent,
    AgentRun,
    CallEvent,
    CallStatus,
    EmailMessage,
    HumanHandover,
    Lead,
    RunState,
    VoiceCall,
)
from app.events.publisher import lock_workspace, publish, serialize_event
from app.services import jobs
from app.services.orchestration.engine import finish, resume
from app.services.orchestration.steps import set_step

router = APIRouter(prefix="/runs", tags=["workflows"])


@router.get("")
async def list_runs(ctx: Viewer, active: bool = False, limit: int = Query(20, ge=1, le=100)):
    stmt = select(AgentRun, Lead).outerjoin(Lead, Lead.id == AgentRun.lead_id).where(AgentRun.workspace_id == ctx.ws_id)
    if active:
        stmt = stmt.where(AgentRun.finished_at.is_(None))
    rows = await ctx.db.execute(stmt.order_by(AgentRun.created_at.desc()).limit(limit))
    return {"items": [out.run(r, lead) for r, lead in rows]}


@router.get("/{run_id}")
async def get_run(run_id: uuid.UUID, ctx: Viewer):
    run = await ctx.get(AgentRun, run_id)
    lead = await ctx.db.get(Lead, run.lead_id) if run.lead_id else None
    events = await ctx.db.scalars(select(AgentEvent).where(AgentEvent.run_id == run.id).order_by(AgentEvent.id))
    return {**out.run(run, lead), "events": [serialize_event(e) for e in events]}


async def _locked(ctx: Ctx, run_id: uuid.UUID) -> AgentRun:
    run = await ctx.get(AgentRun, run_id, lock=True)
    await lock_workspace(ctx.db, ctx.ws_id)
    return run


@router.post("/{run_id}/{action}")
async def control(run_id: uuid.UUID, action: Literal["pause", "resume", "cancel", "approve", "retry"], ctx: Agent):
    run = await _locked(ctx, run_id)
    who = ctx.user.full_name
    finished = run.state in TERMINAL_STATES

    if action == "retry":
        if run.state != RunState.FAILED or not run.resume_state:
            raise HTTPException(409, "Only a failed workflow can be retried.")
        if run.resume_state in (RunState.CALL_INITIATING, RunState.CALL_QUEUED):
            raise HTTPException(409, "A call step is never retried blindly. Request a new call from the lead instead.")
        run.state, run.finished_at, run.error = run.resume_state, None, None
        run.data = {k: v for k, v in run.data.items() if k != "retries"}
        run.steps = {k: ({"status": "pending"} if v["status"] in ("failed", "skipped") or k == "handover" else v) for k, v in run.steps.items()}
        if run.email_message_id and not run.lead_id:
            (await ctx.db.get_one(EmailMessage, run.email_message_id)).processing_status = "processing"
        # The failure's handover is over. Unlinking it lets this run hand over again with the real outcome.
        stale = await ctx.db.scalar(select(HumanHandover).where(HumanHandover.run_id == run.id))
        if stale:
            stale.run_id = None
            if stale.status != "resolved":
                stale.status, stale.resolved_at = "resolved", datetime.now(UTC)
        await resume(ctx.db, run, f"Retried by {who}")
    elif finished:
        raise HTTPException(409, "This workflow has already finished.")
    elif action == "pause":
        run.paused = True
        await publish(ctx.db, ctx.ws_id, "run.paused", f"Paused by {who}", status="waiting", run_id=run.id, lead_id=run.lead_id)
    elif action == "resume":
        if not run.paused:
            raise HTTPException(409, "This workflow is not paused.")
        run.paused = False
        await publish(ctx.db, ctx.ws_id, "run.resumed", f"Resumed by {who}", status="running", run_id=run.id, lead_id=run.lead_id)
        await jobs.enqueue_run(ctx.db, run.id, ctx.ws_id)
    elif action == "approve":
        if run.state != RunState.WAITING_FOR_APPROVAL:
            raise HTTPException(409, "This workflow is not waiting for approval.")
        run.approved = True
        await resume(ctx.db, run, f"Call approved by {who}")
    else:
        call = await ctx.db.scalar(select(VoiceCall).where(VoiceCall.run_id == run.id)
                                   .order_by(VoiceCall.created_at.desc()).limit(1).with_for_update())
        if call and call.status in (CallStatus.INITIATING, CallStatus.ACCEPTED):
            raise HTTPException(409, "The call was already sent to Sarvam, which offers no way to cancel it.")
        if call and call.status == CallStatus.QUEUED:
            call.status, call.ended_at = CallStatus.CANCELLED, datetime.now(UTC)
            ctx.db.add(CallEvent(workspace_id=ctx.ws_id, call_id=call.id, type="cancelled", message=f"Cancelled by {who}"))
            await set_step(ctx.db, run, "call", "skipped", "Cancelled before dialling", silent=True)
        if run.email_message_id and not run.lead_id:
            (await ctx.db.get_one(EmailMessage, run.email_message_id)).processing_status = "stored"
        finish(run, RunState.CANCELLED, f"Cancelled by {who}")
        await publish(ctx.db, ctx.ws_id, "run.cancelled", f"Cancelled by {who}", status="skipped", run_id=run.id, lead_id=run.lead_id)
    ctx.audit(f"run.{action}", run.id)
    await ctx.db.commit()
    return out.run(run, await ctx.db.get(Lead, run.lead_id) if run.lead_id else None)

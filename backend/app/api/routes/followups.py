"""Work for people: follow-ups and handovers."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api import serializers as out
from app.core.permissions import Agent, Viewer
from app.database.models import FollowUp, HumanHandover, Lead
from app.events.publisher import lock_workspace, publish

router = APIRouter(tags=["follow-ups"])


class FollowUpPatch(BaseModel):
    status: Literal["open", "done", "cancelled"] | None = None
    due_at: datetime | None = None
    assignee_id: uuid.UUID | None = None


class HandoverPatch(BaseModel):
    action: Literal["accept", "assign", "resolve", "reopen"]
    assignee_id: uuid.UUID | None = None


@router.get("/follow-ups")
async def list_follow_ups(ctx: Viewer, status: Literal["open", "done", "cancelled"] = "open"):
    rows = await ctx.db.execute(select(FollowUp, Lead).join(Lead, Lead.id == FollowUp.lead_id).where(
        FollowUp.workspace_id == ctx.ws_id, FollowUp.status == status, Lead.deleted_at.is_(None)).order_by(FollowUp.due_at).limit(200))
    return {"items": [out.follow_up(f, lead) for f, lead in rows]}


@router.patch("/follow-ups/{follow_up_id}")
async def patch_follow_up(follow_up_id: uuid.UUID, body: FollowUpPatch, ctx: Agent):
    await lock_workspace(ctx.db, ctx.ws_id)
    row = await ctx.get(FollowUp, follow_up_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    if "assignee_id" in changes:
        row.assignee_id = await ctx.member(body.assignee_id)
    if body.due_at:
        if body.due_at.tzinfo is None:
            raise HTTPException(422, "The due date needs a time zone.")
        row.due_at = body.due_at
    if body.status and body.status != row.status:
        row.status = body.status
        row.completed_at = datetime.now(UTC) if body.status == "done" else None
        if body.status == "done":
            await publish(ctx.db, ctx.ws_id, "followup.completed", f"Follow-up done: {row.title}", lead_id=row.lead_id)
    await ctx.db.commit()
    return out.follow_up(row, await ctx.db.get_one(Lead, row.lead_id))


@router.get("/handovers")
async def list_handovers(ctx: Viewer, status: Literal["active", "resolved"] = "active"):
    states = ["open", "accepted"] if status == "active" else ["resolved"]
    rows = await ctx.db.execute(select(HumanHandover, Lead).join(Lead, Lead.id == HumanHandover.lead_id).where(
        HumanHandover.workspace_id == ctx.ws_id, HumanHandover.status.in_(states), Lead.deleted_at.is_(None)).order_by(HumanHandover.due_at).limit(200))
    return {"items": [out.handover(h, lead) for h, lead in rows]}


@router.patch("/handovers/{handover_id}")
async def patch_handover(handover_id: uuid.UUID, body: HandoverPatch, ctx: Agent):
    await lock_workspace(ctx.db, ctx.ws_id)
    row = await ctx.get(HumanHandover, handover_id, lock=True)
    lead = await ctx.db.get_one(Lead, row.lead_id)
    if (row.status == "resolved") != (body.action == "reopen"):
        raise HTTPException(409, "This handover is already resolved." if row.status == "resolved" else "This handover is still open.")
    if body.action == "reopen":
        row.status, row.resolved_at = "accepted" if row.assigned_to else "open", None
        message = f"Handover reopened by {ctx.user.full_name}"
    elif body.action == "resolve":
        row.status, row.resolved_at = "resolved", datetime.now(UTC)
        message = f"Handover resolved by {ctx.user.full_name}"
    else:
        # Taking over and assigning both make that person the lead's owner.
        person = ctx.user.id if body.action == "accept" else await ctx.member(body.assignee_id)
        if body.action == "accept" and row.status == "accepted" and row.assigned_to not in (None, ctx.user.id):
            raise HTTPException(409, "Someone else already took this over.")
        row.assigned_to = lead.owner_id = person
        row.status = "accepted" if body.action == "accept" else row.status
        message = f"{ctx.user.full_name} took over {lead.public_id}" if body.action == "accept" else f"{lead.public_id} reassigned"
    await publish(ctx.db, ctx.ws_id, f"handover.{body.action}", message, lead_id=lead.id, run_id=row.run_id)
    ctx.audit(f"handover.{body.action}", row.id)
    await ctx.db.commit()
    return out.handover(row, lead)

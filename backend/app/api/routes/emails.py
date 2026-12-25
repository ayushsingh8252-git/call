from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from app.api import serializers as out
from app.core.permissions import Agent, Viewer
from app.database.models import EmailMessage, Lead
from app.services import demo, jobs
from app.services.email.service import ingest, process_email
from app.services.provider_config import get_integration

router = APIRouter(prefix="/emails", tags=["emails"])


class DemoEmail(BaseModel):
    sample: Literal["enquiry", "no_phone", "newsletter"] = "enquiry"


@router.get("")
async def list_emails(ctx: Viewer, q: str = Query("", max_length=100),
                      filter: Literal["all", "unread", "leads", "ignored"] = "all", limit: int = Query(50, ge=1, le=100)):
    base = EmailMessage.workspace_id == ctx.ws_id
    stmt = select(EmailMessage, Lead).outerjoin(Lead, Lead.id == EmailMessage.lead_id).where(base)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(EmailMessage.from_name.ilike(like), EmailMessage.from_email.ilike(like),
                              EmailMessage.subject.ilike(like), EmailMessage.body_text.ilike(like)))
    if filter == "unread":
        stmt = stmt.where(EmailMessage.is_read.is_(False))
    elif filter == "leads":
        stmt = stmt.where(EmailMessage.lead_id.is_not(None))
    elif filter == "ignored":
        stmt = stmt.where(EmailMessage.processing_status == "ignored")
    rows = await ctx.db.execute(stmt.order_by(EmailMessage.received_at.desc()).limit(limit))
    unread = await ctx.db.scalar(select(func.count()).select_from(EmailMessage).where(base, EmailMessage.is_read.is_(False)))
    return {"items": [out.email(e, lead) for e, lead in rows], "unread": unread}


@router.get("/{email_id}")
async def get_email(email_id: uuid.UUID, ctx: Viewer):
    email = await ctx.get(EmailMessage, email_id)
    if not email.is_read:
        email.is_read = True
        await ctx.db.commit()
    return out.email(email, await ctx.db.get(Lead, email.lead_id) if email.lead_id else None, full=True)


@router.post("/{email_id}/process", status_code=202)
async def process(email_id: uuid.UUID, ctx: Agent):
    """Runs the workflow on a message that was only stored, ignored or failed."""
    email = await ctx.get(EmailMessage, email_id, lock=True)
    if email.processing_status in ("processing", "processed"):
        raise HTTPException(409, "This email was already processed.")
    await process_email(ctx.db, email, forced=True)
    ctx.audit("email.processed", email.id)
    await ctx.db.commit()
    return {"ok": True}


@router.post("/sync", status_code=202)
async def sync(ctx: Agent):
    row = await get_integration(ctx.db, ctx.ws_id, "gmail")
    if not row or not row.secrets_encrypted or not row.enabled:
        raise HTTPException(409, "Gmail is not connected.")
    await jobs.enqueue(ctx.db, "gmail.sync", {"integration_id": str(row.id)}, workspace_id=ctx.ws_id, dedupe_key=f"gmail:{row.id}")
    await ctx.db.commit()
    return {"ok": True}


@router.post("/demo", status_code=201)
async def demo_email(body: DemoEmail, ctx: Agent):
    if not ctx.workspace.is_demo:
        raise HTTPException(403, "Demo emails only exist in the demo workspace.")
    email_id = await ingest(ctx.db, ctx.ws_id, "demo", demo.demo_email(body.sample), is_demo=True)
    await ctx.db.commit()
    return {"id": str(email_id)}

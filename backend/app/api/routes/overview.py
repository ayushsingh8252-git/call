from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api import serializers as out
from app.core.permissions import Viewer
from app.database.models import (
    AgentEvent,
    AgentRun,
    CallStatus,
    Enquiry,
    FollowUp,
    Heartbeat,
    HumanHandover,
    Lead,
    LeadAnalysis,
    LlmUsage,
    VoiceCall,
)
from app.events.publisher import serialize_event
from app.schemas.settings import WorkspaceSettings
from app.services.provider_config import get_integration, get_llms, get_voice

router = APIRouter(tags=["overview"])
DAYS = 14


@router.get("/status")
async def status(ctx: Viewer):
    """Facts behind the status bar."""
    db = ctx.db
    beat = await db.scalar(select(Heartbeat.beat_at).where(Heartbeat.name == "worker"))
    worker_ok = bool(beat and beat > datetime.now(UTC) - timedelta(seconds=30))
    llms, voice = await get_llms(db, ctx.ws_id), await get_voice(db, ctx.ws_id)
    gmail = await get_integration(db, ctx.ws_id, "gmail")
    if not worker_ok:
        ai = {"state": "down", "label": "Worker offline"}
    elif not llms:
        ai = {"state": "setup", "label": "AI key needed"}
    else:
        ai = {"state": "ok", "label": " + ".join(p.label for p, _ in llms.values())}
    if gmail and gmail.secrets_encrypted:
        email = ({"state": "down", "label": "Sync failing"} if gmail.last_error else
                 {"state": "ok", "label": gmail.config.get("email", "Connected")} if gmail.last_ok_at else
                 {"state": "busy", "label": "First sync"})
    else:
        email = {"state": "setup", "label": "Not connected"}
    active = await db.scalar(select(func.count()).select_from(AgentRun).where(
        AgentRun.workspace_id == ctx.ws_id, AgentRun.finished_at.is_(None)))
    last = await db.scalar(select(func.max(AgentEvent.created_at)).where(AgentEvent.workspace_id == ctx.ws_id))
    people = await db.scalar(select(func.count()).select_from(HumanHandover).where(
        HumanHandover.workspace_id == ctx.ws_id, HumanHandover.status == "open"))
    return {"ai": ai, "email": email, "active_runs": active, "needs_person": people, "last_event_at": out.iso(last),
            "voice": {"state": "ok", "label": "Sarvam ready"} if not voice.problem else
                     {"state": "setup", "label": "Not configured" if voice.missing else "Switched off"}}


@router.get("/overview")
async def overview(ctx: Viewer):
    db, ws = ctx.db, ctx.ws_id

    async def count(model, *where) -> int:
        return await db.scalar(select(func.count()).select_from(model).where(model.workspace_id == ws, *where)) or 0

    async def groups(column, *where) -> dict[str, int]:
        rows = await db.execute(select(column, func.count()).where(*where).group_by(column))
        return {str(k): n for k, n in rows if k is not None}

    live = (Lead.workspace_id == ws, Lead.deleted_at.is_(None))
    spend = (await db.execute(select(func.count(), func.coalesce(func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens), 0),
                                     func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(LlmUsage.workspace_id == ws))).one()
    leads = await db.scalars(select(Lead).where(*live).order_by(Lead.created_at.desc()).limit(6))
    events = await db.scalars(select(AgentEvent).where(AgentEvent.workspace_id == ws).order_by(AgentEvent.id.desc()).limit(10))
    # Days as the business sees them, with the empty ones filled in.
    zone = WorkspaceSettings.model_validate(ctx.workspace.settings).timezone
    today = datetime.now(ZoneInfo(zone)).date()
    day = func.date(func.timezone(zone, Enquiry.created_at))
    seen = {(d, s): n for d, s, n in await db.execute(
        select(day, Enquiry.source, func.count()).where(
            Enquiry.workspace_id == ws, Enquiry.created_at > datetime.now(UTC) - timedelta(days=DAYS + 1)).group_by(day, Enquiry.source))}
    dates = [today - timedelta(days=DAYS - 1 - i) for i in range(DAYS)]
    # From arrival to a verdict. Runs that waited for a key count too, so the median is used.
    speed = await db.scalar(select(func.percentile_cont(0.5).within_group(
        func.extract("epoch", LeadAnalysis.created_at - AgentRun.created_at))).select_from(LeadAnalysis).join(
        AgentRun, AgentRun.id == LeadAnalysis.run_id).where(LeadAnalysis.workspace_id == ws))
    return {
        "daily": [{"date": d.isoformat(), "website": seen.get((d, "website_form"), 0), "email": seen.get((d, "email"), 0)} for d in dates],
        "median_seconds_to_qualify": round(float(speed), 1) if speed is not None else None,
        "metrics": {
            "enquiries": await count(Enquiry),
            "website_leads": await count(Lead, Lead.source == "website_form", Lead.deleted_at.is_(None)),
            "email_leads": await count(Lead, Lead.source == "email", Lead.deleted_at.is_(None)),
            "qualified": await count(Lead, Lead.temperature.in_(["HOT", "WARM"]), Lead.deleted_at.is_(None)),
            "calls_initiated": await count(VoiceCall, VoiceCall.initiated_at.is_not(None)),
            "calls_connected": await count(VoiceCall, VoiceCall.status == CallStatus.COMPLETED),
            "open_handovers": await count(HumanHandover, HumanHandover.status != "resolved"),
            "pending_follow_ups": await count(FollowUp, FollowUp.status == "open"),
        },
        "temperatures": await groups(Lead.temperature, *live),
        "call_outcomes": await groups(VoiceCall.status, VoiceCall.workspace_id == ws, VoiceCall.initiated_at.is_not(None)),
        "ai_usage": {"requests": spend[0], "tokens": int(spend[1]), "cost_usd": round(float(spend[2]), 4)},
        "recent_leads": [out.lead(x) for x in leads],
        "recent_events": [serialize_event(e) for e in events],
    }

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select, true

from app.api import serializers as out
from app.api.periods import local_now, starts
from app.api.routes.leads import Filter, matches
from app.core.permissions import Viewer
from app.database.models import (
    AgentEvent,
    AgentRun,
    Enquiry,
    Heartbeat,
    HumanHandover,
    Lead,
    LeadAnalysis,
    LlmUsage,
)
from app.services.provider_config import get_integration, get_llms, get_voice

router = APIRouter(tags=["overview"])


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
    people = await db.scalar(select(func.count()).select_from(HumanHandover).join(Lead, Lead.id == HumanHandover.lead_id).where(
        HumanHandover.workspace_id == ctx.ws_id, HumanHandover.status == "open", Lead.deleted_at.is_(None)))
    return {"ai": ai, "email": email, "active_runs": active, "needs_person": people, "last_event_at": out.iso(last),
            "voice": {"state": "ok", "label": "Sarvam ready"} if not voice.problem else
                     {"state": "setup", "label": "Not configured" if voice.missing else "Switched off"}}


STAGES: tuple[tuple[str, Filter], ...] = (
    ("leads", "all"), ("qualified", "qualified"), ("called", "called"), ("answered", "call_completed"), ("won", "won"))


@router.get("/overview")
async def overview(ctx: Viewer, days: int = Query(7, ge=1, le=90)):
    """`days` counts today, so 1 means today. Each period is compared with the one before it, up to the same time of day."""
    db, ws = ctx.db, ctx.ws_id
    now = local_now(ctx)
    start, back = starts(now, days), timedelta(days=days)
    live = (Lead.workspace_id == ws, Lead.deleted_at.is_(None))

    async def count(model, *where) -> int:
        return await db.scalar(select(func.count()).select_from(model).where(model.workspace_id == ws, *where)) or 0

    async def stages(begin: datetime, end: datetime) -> list[int]:
        """Of the leads that arrived in this period, how many got this far."""
        columns = [func.count().filter(true(), *matches(f)) for _, f in STAGES]
        return list((await db.execute(select(*columns).select_from(Lead).where(*live, Lead.created_at >= begin, Lead.created_at < end))).one())

    reached, before = await stages(start, now), await stages(start - back, now - back)
    temperatures = await db.execute(select(Lead.temperature, func.count()).where(
        *live, Lead.created_at >= start, Lead.temperature.is_not(None)).group_by(Lead.temperature))
    spend = (await db.execute(select(func.count(), func.coalesce(func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens), 0),
                                     func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(LlmUsage.workspace_id == ws))).one()
    leads = await db.scalars(select(Lead).where(*live).order_by(Lead.created_at.desc()).limit(6))
    # Enquiries by day, or by hour when the period is today, with the empty ones filled in.
    unit, size = ("hour", timedelta(hours=1)) if days == 1 else ("day", timedelta(days=1))
    slot = func.date_trunc(unit, func.timezone(str(now.tzinfo), Enquiry.created_at))
    seen = {(at, source): n for at, source, n in await db.execute(select(slot, Enquiry.source, func.count()).where(
        Enquiry.workspace_id == ws, Enquiry.created_at >= start).group_by(slot, Enquiry.source))}
    first = start.replace(tzinfo=None)
    slots = [first + size * i for i in range(24 if days == 1 else days)]
    # From arrival to a verdict. Runs that waited for a key count too, so the median is used.
    speed = await db.scalar(select(func.percentile_cont(0.5).within_group(
        func.extract("epoch", LeadAnalysis.created_at - AgentRun.created_at))).select_from(LeadAnalysis).join(
        AgentRun, AgentRun.id == LeadAnalysis.run_id).where(LeadAnalysis.workspace_id == ws, LeadAnalysis.created_at >= start))
    return {
        "days": days,
        "stages": [{"key": key, "filter": f, "count": n, "before": b}
                   for (key, f), n, b in zip(STAGES, reached, before, strict=True)],
        "unit": unit,
        "series": [{"at": at.isoformat(), "website": seen.get((at, "website_form"), 0), "email": seen.get((at, "email"), 0)} for at in slots],
        "median_seconds_to_qualify": round(float(speed), 1) if speed is not None else None,
        "temperatures": {t: n for t, n in temperatures},
        "enquiries_ever": await count(Enquiry),
        "last_enquiry_at": out.iso(await db.scalar(select(func.max(Enquiry.created_at)).where(Enquiry.workspace_id == ws))),
        "ai_usage": {"requests": spend[0], "tokens": int(spend[1]), "cost_usd": round(float(spend[2]), 4)},
        "recent_leads": [out.lead(x) for x in leads],
    }

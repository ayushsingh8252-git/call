from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api import serializers as out
from app.core.permissions import Agent, Viewer
from app.database.models import CallEvent, CallTranscript, Lead, VoiceCall
from app.providers.voice.base import VoiceError
from app.services.provider_config import get_voice

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("")
async def list_calls(ctx: Viewer, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    rows = await ctx.db.execute(select(VoiceCall, Lead).join(Lead, Lead.id == VoiceCall.lead_id).where(
        VoiceCall.workspace_id == ctx.ws_id).order_by(VoiceCall.created_at.desc()).limit(limit).offset(offset))
    return {"items": [out.call(c, lead) for c, lead in rows]}


@router.get("/{call_id}")
async def get_call(call_id: uuid.UUID, ctx: Viewer):
    call = await ctx.get(VoiceCall, call_id)
    events = await ctx.db.scalars(select(CallEvent).where(CallEvent.call_id == call.id).order_by(CallEvent.created_at))
    transcript = await ctx.db.scalar(select(CallTranscript).where(CallTranscript.call_id == call.id))
    return {**out.call(call, await ctx.db.get_one(Lead, call.lead_id), full=True),
            "events": [{"id": str(e.id), "type": e.type, "message": e.message, "created_at": out.iso(e.created_at)} for e in events],
            "transcript": transcript.turns if transcript else None}


@router.get("/{call_id}/recording")
async def recording(call_id: uuid.UUID, ctx: Agent):
    call = await ctx.get(VoiceCall, call_id)
    voice = await get_voice(ctx.db, ctx.ws_id)
    if not call.recording_available or not call.interaction_id or not voice.provider:
        raise HTTPException(404, "No recording is available for this call.")
    ctx.audit("call.recording_played", call.id)
    await ctx.db.commit()
    chunks = voice.provider.stream_recording(call.interaction_id)
    try:
        first = await anext(chunks)
    except StopAsyncIteration:
        raise HTTPException(404, "The recording is empty.") from None
    except VoiceError as exc:
        raise HTTPException(502, str(exc)) from exc

    async def body():
        yield first
        async for chunk in chunks:
            yield chunk
    return StreamingResponse(body(), media_type="audio/wav", headers={"Cache-Control": "private, no-store"})

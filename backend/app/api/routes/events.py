from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.permissions import Viewer
from app.core.security import make_token, read_token
from app.database.models import AgentEvent
from app.events.publisher import serialize_event
from app.events.websocket_manager import manager

router = APIRouter(prefix="/events", tags=["events"])


@router.get("")
async def list_events(ctx: Viewer, limit: int = Query(50, ge=1, le=200), before: int | None = None):
    stmt = select(AgentEvent).where(AgentEvent.workspace_id == ctx.ws_id)
    if before:
        stmt = stmt.where(AgentEvent.id < before)
    rows = await ctx.db.scalars(stmt.order_by(AgentEvent.id.desc()).limit(limit))
    return {"items": [serialize_event(e) for e in rows]}


@router.get("/ticket")
async def ticket(ctx: Viewer):
    """A one-minute ticket for opening the live stream, bound to this workspace."""
    last = await ctx.db.scalar(select(func.max(AgentEvent.id)).where(AgentEvent.workspace_id == ctx.ws_id))
    url = get_settings().backend_url.replace("http", "ws", 1) + "/api/events/ws"
    return {"url": url, "last_id": last or 0,
            "ticket": make_token("events", timedelta(minutes=1), ws=str(ctx.ws_id), sub=str(ctx.user.id))}


@router.websocket("/ws")
async def stream(socket: WebSocket, ticket: str, after: int = 0):
    claims = read_token(ticket, "events")
    origin = socket.headers.get("origin")
    if not claims or (origin and origin != get_settings().frontend_url):
        await socket.close(code=4401)
        return
    await socket.accept()
    try:
        await manager.serve(socket, uuid.UUID(claims["ws"]), after)
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client went away; it reconnects with its last event id

"""The only way activity reaches the UI: a row in agent_events, committed with the work it describes."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AgentEvent

CHANNEL = "pickup_events"


async def lock_workspace(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Serialises short writes per workspace.

    Keeps event ids in commit order, so "replay everything after id N" can never
    skip one, and makes duplicate detection race-free. Released at commit. Never
    hold it across a network call.
    """
    await db.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": str(workspace_id)})


async def publish(db: AsyncSession, workspace_id: uuid.UUID, type: str, message: str, *, status: str = "completed",
                  run_id: uuid.UUID | None = None, lead_id: uuid.UUID | None = None,
                  result: dict[str, Any] | None = None) -> AgentEvent:
    await lock_workspace(db, workspace_id)
    event = AgentEvent(workspace_id=workspace_id, type=type, message=message[:400], status=status,
                       run_id=run_id, lead_id=lead_id, result=result or {})
    db.add(event)
    await db.flush()
    # NOTIFY is transactional: listeners hear it only if this commits.
    await db.execute(text("select pg_notify(:c, :p)"),
                     {"c": CHANNEL, "p": json.dumps({"ws": str(workspace_id), "id": event.id})})
    return event


def serialize_event(e: AgentEvent) -> dict[str, Any]:
    created: datetime = e.created_at
    return {"id": e.id, "type": e.type, "status": e.status, "message": e.message, "result": e.result,
            "run_id": str(e.run_id) if e.run_id else None, "lead_id": str(e.lead_id) if e.lead_id else None,
            "created_at": created.isoformat()}

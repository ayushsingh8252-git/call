from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Response
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.permissions import Db
from app.database.models import Heartbeat, Job

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def live():
    return {"ok": True}


@router.get("/readyz")
async def ready(response: Response, db: Db):
    """Ready means the database answers and is migrated. Worker and queue state are reported alongside."""
    try:
        beat = await db.scalar(select(Heartbeat.beat_at).where(Heartbeat.name == "worker"))
        counts = {k: n for k, n in await db.execute(select(Job.status, func.count()).group_by(Job.status))}
    except (SQLAlchemyError, OSError):
        response.status_code = 503
        return {"ok": False, "database": "unavailable"}
    return {"ok": True, "database": "ok", "worker": bool(beat and beat > datetime.now(UTC) - timedelta(seconds=30)),
            "jobs": {"queued": counts.get("queued", 0), "running": counts.get("running", 0), "failed": counts.get("failed", 0)}}

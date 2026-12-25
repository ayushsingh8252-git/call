"""Postgres-backed job queue (FOR UPDATE SKIP LOCKED)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Job

LOCK_TIMEOUT = timedelta(minutes=5)


async def enqueue(db: AsyncSession, kind: str, payload: dict[str, Any], *, workspace_id: uuid.UUID | None = None,
                  run_at: datetime | None = None, dedupe_key: str | None = None) -> None:
    """Adds a job. With a dedupe key, an already queued twin keeps the earlier run time."""
    stmt = insert(Job).values(id=uuid.uuid4(), kind=kind, payload=payload, workspace_id=workspace_id,
                              dedupe_key=dedupe_key, run_at=run_at or datetime.now(UTC))
    if dedupe_key:
        # The predicate must be a literal. As a bound parameter it stops matching the partial index
        # once Postgres switches the prepared statement to a generic plan (after five executions).
        stmt = stmt.on_conflict_do_update(
            index_elements=[Job.dedupe_key], index_where=text("status = 'queued'"),
            set_={"run_at": func.least(Job.run_at, stmt.excluded.run_at)})
    await db.execute(stmt)


async def enqueue_run(db: AsyncSession, run_id: uuid.UUID, workspace_id: uuid.UUID, run_at: datetime | None = None) -> None:
    await enqueue(db, "run.advance", {"run_id": str(run_id)}, workspace_id=workspace_id, run_at=run_at,
                  dedupe_key=f"run:{run_id}")


async def claim(db: AsyncSession) -> Job | None:
    now = datetime.now(UTC)
    # A job locked for too long belonged to a worker that died.
    await db.execute(update(Job).where(Job.status == "running", Job.locked_at < now - LOCK_TIMEOUT)
                     .values(status="queued", locked_at=None, dedupe_key=None))
    job = await db.scalar(select(Job).where(Job.status == "queued", Job.run_at <= now)
                          .order_by(Job.run_at).limit(1).with_for_update(skip_locked=True))
    if job:
        job.status, job.locked_at, job.attempts = "running", now, job.attempts + 1
    return job

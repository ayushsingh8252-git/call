"""Background worker: python -m app.workers.tasks"""
from __future__ import annotations

import asyncio
import logging
import signal
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.logging import redact, setup_logging
from app.database.models import Heartbeat, Job
from app.database.session import engine, transaction
from app.services import jobs
from app.services.email.service import schedule_syncs, sync_gmail
from app.services.orchestration.engine import advance, resume_configured
from app.services.voice.results import reconcile

log = logging.getLogger("worker")
CONCURRENCY = 6
IDLE_SECONDS = 0.4

HANDLERS = {
    "run.advance": lambda p: advance(uuid.UUID(p["run_id"])),
    "gmail.sync": lambda p: sync_gmail(uuid.UUID(p["integration_id"])),
    "call.reconcile": lambda p: reconcile(uuid.UUID(p["call_id"])),
}


async def run_one() -> bool:
    """Claims and runs one due job. Returns False if there was none."""
    async with transaction() as db:
        job = await jobs.claim(db)
    if not job:
        return False
    started, error = time.monotonic(), None
    try:
        await HANDLERS[job.kind](job.payload)
    except Exception as exc:
        log.exception("job failed: %s", job.kind, extra={"job_id": str(job.id)})
        error = redact(f"{type(exc).__name__}: {exc}")[:1000]
    async with transaction() as db:
        row = await db.get(Job, job.id, with_for_update=True)
        if row:
            row.last_error, row.locked_at = error, None
            if error and row.attempts < row.max_attempts:
                row.status, row.dedupe_key = "queued", None
                row.run_at = datetime.now(UTC) + timedelta(seconds=10 * 2 ** row.attempts)
            else:
                row.status, row.finished_at = ("failed" if error else "done"), datetime.now(UTC)
    log.info("job %s %s", job.kind, "failed" if error else "done",
             extra={"job_id": str(job.id), "duration_ms": int((time.monotonic() - started) * 1000)})
    return True


async def drain(limit: int = 200) -> None:
    """Runs everything that is due. Used by tests."""
    for _ in range(limit):
        if not await run_one():
            return


async def _loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            busy = await run_one()
        except Exception:
            log.exception("queue unavailable")
            busy = False
            await asyncio.sleep(2)
        if not busy:
            await asyncio.sleep(IDLE_SECONDS)


async def _scheduler(stop: asyncio.Event) -> None:
    next_sync = next_clean = 0.0
    while not stop.is_set():
        try:
            async with transaction() as db:
                now = datetime.now(UTC)
                await db.execute(insert(Heartbeat).values(name="worker", beat_at=now)
                                 .on_conflict_do_update(index_elements=["name"], set_={"beat_at": now}))
                if time.monotonic() >= next_clean:
                    await db.execute(delete(Job).where(Job.status == "done", Job.finished_at < now - timedelta(days=3)))
                    next_clean = time.monotonic() + 3600
            if time.monotonic() >= next_sync:
                await schedule_syncs()
                next_sync = time.monotonic() + get_settings().email_poll_seconds
        except Exception:
            log.exception("scheduler tick failed")
        await asyncio.sleep(5)


async def main() -> None:
    setup_logging(get_settings().log_level)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    log.info("worker started")
    try:
        await resume_configured()
    except Exception:
        log.exception("could not resume waiting workflows")
    await asyncio.gather(_scheduler(stop), *(_loop(stop) for _ in range(CONCURRENCY)))
    await engine.dispose()
    log.info("worker stopped")


if __name__ == "__main__":
    asyncio.run(main())

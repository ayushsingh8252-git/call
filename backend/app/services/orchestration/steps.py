"""The visible workflow. A step's state changes only here, together with a persisted event."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AgentRun
from app.events.publisher import publish

STEPS: list[tuple[str, str]] = [
    ("received", "Enquiry received"),
    ("intake", "Lead intake"),
    ("extract", "Extracting details"),
    ("analyse", "Analysing intent"),
    ("classify", "Classifying lead"),
    ("brief", "Preparing call brief"),
    ("eligibility", "Checking call eligibility"),
    ("call", "Voice call"),
    ("result", "Processing call result"),
    ("handover", "Human handover"),
]
KEYS = [k for k, _ in STEPS]
OPEN = {"pending", "running", "waiting", "waiting_config", "waiting_approval"}


def initial_steps() -> dict[str, Any]:
    return {k: {"status": "pending"} for k in KEYS}


async def set_step(db: AsyncSession, run: AgentRun, key: str, status: str, message: str, *, type: str | None = None,
                   result: dict[str, Any] | None = None, detail: str | None = None, silent: bool = False) -> None:
    now = datetime.now(UTC).isoformat()
    step = {**run.steps.get(key, {}), "status": status, "detail": detail or message}
    if status == "running":
        step.update(started_at=now, finished_at=None)
    elif status in ("completed", "failed", "skipped"):
        step.setdefault("started_at", now)
        step["finished_at"] = now
    if result and "checks" in result:
        step["checks"] = result["checks"]
    run.steps = {**run.steps, key: step}
    await db.flush()
    if not silent:
        await publish(db, run.workspace_id, type or f"{key}.{status}", message, status=status, run_id=run.id,
                      lead_id=run.lead_id, result={"step": key, **(result or {})})


def skip_open_steps(run: AgentRun, reason: str, keep: tuple[str, ...] = ()) -> None:
    run.steps = {k: ({**v, "status": "skipped", "detail": reason}
                     if v["status"] in OPEN and k not in keep else v) for k, v in run.steps.items()}

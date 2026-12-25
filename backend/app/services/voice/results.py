"""Applies a provider's final call result exactly once, whether it came by webhook or by lookup."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    CallEvent,
    CallStatus,
    CallTranscript,
    RunState,
    VoiceCall,
    Workspace,
)
from app.database.session import transaction
from app.events.publisher import publish
from app.providers.voice.base import CallResult, VoiceError
from app.schemas.settings import WorkspaceSettings
from app.services import jobs
from app.services.orchestration.engine import lock_run, suppress
from app.services.orchestration.steps import set_step
from app.services.provider_config import get_voice

log = logging.getLogger(__name__)
DND = re.compile(r"\b(ndnc|dnd|do not disturb)\b", re.I)
OPEN = {CallStatus.INITIATING, CallStatus.ACCEPTED, CallStatus.UNKNOWN}
GIVE_UP_AFTER = timedelta(hours=2)


async def apply_result(db: AsyncSession, call_id: uuid.UUID, r: CallResult, via: str) -> bool:
    """False if this result was already applied."""
    # Same lock order as the engine: run first, then call.
    run_id = await db.scalar(select(VoiceCall.run_id).where(VoiceCall.id == call_id))
    run = await lock_run(db, run_id)
    call = await db.get_one(VoiceCall, call_id, with_for_update=True, populate_existing=True)
    if call.provider_call_id and call.provider_call_id != r.provider_call_id:
        raise ValueError("Result belongs to a different call")
    label = r.status.replace("_", " ")
    fresh = await db.scalar(insert(CallEvent).values(
        id=uuid.uuid4(), workspace_id=call.workspace_id, call_id=call.id, type="result",
        message=f"Sarvam reported: {label} ({via})", dedupe_key=f"{call.provider}:{r.provider_call_id}:result",
    ).on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(CallEvent.id))
    if not fresh or call.status not in OPEN:
        return False
    ws = WorkspaceSettings.model_validate((await db.get_one(Workspace, call.workspace_id)).settings)
    call.provider_call_id, call.interaction_id = r.provider_call_id, r.interaction_id
    call.status, call.duration_seconds, call.ended_at = r.status, r.duration_seconds, datetime.now(UTC)
    call.error = r.failure_reason[:500] if r.failure_reason else None
    call.recording_available = bool(r.interaction_id and ws.recordings_enabled)
    if r.transcript:
        db.add(CallTranscript(workspace_id=call.workspace_id, call_id=call.id, turns=r.transcript))
        call.transcript_available = True
    if r.failure_reason and DND.search(r.failure_reason):
        await suppress(db, call.workspace_id, call.phone, "Number is on the Do Not Disturb registry")
    ok = r.status == "completed"
    message = f"Call completed in {int(r.duration_seconds + 0.5)} seconds" if ok and r.duration_seconds else f"Call result: {label}"
    if run.state in (RunState.CALL_INITIATING, RunState.CALL_IN_PROGRESS):
        run.state = RunState.CALL_COMPLETED
        run.data = {**run.data, "agent_variables": r.variables}
        await set_step(db, run, "call", "completed" if ok else "failed", message, type=f"call.{r.status}",
                       detail=call.error or message, result={"call_id": str(call.id)})
        await jobs.enqueue_run(db, run.id, run.workspace_id)
    else:
        await publish(db, call.workspace_id, f"call.{r.status}", f"{message} (arrived late)", run_id=run.id,
                      lead_id=call.lead_id, result={"call_id": str(call.id)})
    return True


async def reconcile(call_id: uuid.UUID) -> None:
    """Asks the provider for the result when no webhook arrived."""
    async with transaction() as db:
        call = await db.get(VoiceCall, call_id)
        if not call or call.status != CallStatus.ACCEPTED or not call.provider_call_id or not call.initiated_at:
            return
        voice = await get_voice(db, call.workspace_id)
    result, problem = None, "Sarvam has not reported a result yet"
    if voice.provider:
        try:
            result = await voice.provider.get_call_status(call.provider_call_id, call.initiated_at)
        except VoiceError as exc:
            problem = str(exc)
    async with transaction() as db:
        if result:
            await apply_result(db, call_id, result, "status check")
        elif datetime.now(UTC) - call.initiated_at < GIVE_UP_AFTER:
            log.info("call result still pending: %s", problem)
            await jobs.enqueue(db, "call.reconcile", {"call_id": str(call_id)}, workspace_id=call.workspace_id,
                               run_at=datetime.now(UTC) + timedelta(minutes=10), dedupe_key=f"reconcile:{call_id}")
        else:
            run = await lock_run(db, call.run_id)
            row = await db.get_one(VoiceCall, call_id, with_for_update=True, populate_existing=True)
            if row.status != CallStatus.ACCEPTED or run.state != RunState.CALL_IN_PROGRESS:
                return
            row.status, row.error, run.state = CallStatus.UNKNOWN, problem[:500], RunState.CALL_COMPLETED
            await set_step(db, run, "call", "failed", f"No call result after 2 hours. {problem}", type="call.unknown")
            await jobs.enqueue_run(db, run.id, run.workspace_id)

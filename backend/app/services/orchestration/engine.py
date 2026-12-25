"""Persistent workflow state machine.

Each handler does one state's work and commits the next state together with its
events. Network calls happen between transactions, never inside one. If the worker
dies, the job is picked up again and continues from the last committed state.

The one step that cannot simply be repeated is placing a call: see _initiate_call.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.models import (
    TERMINAL_STATES,
    AgentRun,
    CallEvent,
    CallStatus,
    CallTranscript,
    EmailMessage,
    Enquiry,
    Lead,
    LeadAnalysis,
    RunState,
    Suppression,
    VoiceCall,
    Workspace,
)
from app.database.session import engine as db_engine
from app.database.session import transaction
from app.events.publisher import lock_workspace, publish
from app.providers.llm.base import LLMError, LLMProvider
from app.providers.voice.base import CallOutcomeUnknown, CallRejected, CallRequest, VoiceError
from app.schemas.settings import WorkspaceSettings
from app.services import jobs
from app.services.email.filters import classify_headers, strip_quoted
from app.services.human_handover.service import create_follow_up, create_handover
from app.services.lead_intake.service import (
    LeadFields,
    add_enquiry,
    find_duplicate,
    mask_phone,
    normalize_email,
    upsert_lead,
)
from app.services.lead_intelligence import prompts
from app.services.lead_intelligence import service as ai
from app.services.orchestration.steps import initial_steps, set_step, skip_open_steps
from app.services.provider_config import get_llm, get_voice
from app.services.voice.eligibility import check_eligibility, is_suppressed, opening_line

log = logging.getLogger(__name__)
RETRY_DELAYS = [timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10)]
RECONCILE_AFTER = timedelta(minutes=10)


class Halt(Exception):
    """The run was paused, cancelled or finished by someone else; stop quietly."""


@asynccontextmanager
async def run_lock(name: str):
    """Session-level lock: one worker per run (or mailbox) at a time."""
    async with db_engine.connect() as conn:
        got = await conn.scalar(text("select pg_try_advisory_lock(hashtextextended(:k, 1))"), {"k": name})
        await conn.commit()
        try:
            yield got
        finally:
            if got:
                await conn.execute(text("select pg_advisory_unlock(hashtextextended(:k, 1))"), {"k": name})
                await conn.commit()


async def start_run(db: AsyncSession, workspace_id: uuid.UUID, source: str, title: str, message: str, *,
                    lead: Lead | None = None, enquiry_id: uuid.UUID | None = None,
                    email_message_id: uuid.UUID | None = None) -> AgentRun:
    run = AgentRun(workspace_id=workspace_id, source=source, title=title[:200], lead_id=lead.id if lead else None,
                   enquiry_id=enquiry_id, email_message_id=email_message_id, state=RunState.RECEIVED,
                   steps=initial_steps(), data={})
    db.add(run)
    await db.flush()
    await set_step(db, run, "received", "completed", message, type="enquiry.received", result={"source": source})
    await jobs.enqueue_run(db, run.id, workspace_id)
    return run


async def lock_run(db: AsyncSession, run_id: uuid.UUID) -> AgentRun | None:
    """Lock order everywhere: run, then workspace, then the rest. Prevents deadlocks."""
    run = await db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run:
        await lock_workspace(db, run.workspace_id)
    return run


async def load(db: AsyncSession, run_id: uuid.UUID, expect: str | None = None) -> tuple[AgentRun, Workspace, WorkspaceSettings]:
    """Locks the run row, so pause and cancel can never interleave with a transition."""
    run = await lock_run(db, run_id)
    if run is None or run.paused or (expect and run.state != expect):
        raise Halt
    ws = await db.get_one(Workspace, run.workspace_id)
    return run, ws, WorkspaceSettings.model_validate(ws.settings)


async def lead_of(db: AsyncSession, run: AgentRun) -> Lead:
    return await db.get_one(Lead, run.lead_id)


def finish(run: AgentRun, state: RunState, reason: str) -> None:
    run.state, run.finished_at, run.wait_reason = state, datetime.now(UTC), None
    skip_open_steps(run, reason)


async def wait_for_config(db: AsyncSession, run: AgentRun, step: str, reason: str, resume: RunState, missing: str) -> None:
    run.state, run.resume_state, run.wait_reason = RunState.WAITING_FOR_CONFIGURATION, resume, reason
    run.data = {**run.data, "missing": missing}
    await set_step(db, run, step, "waiting_config", reason, type=f"{missing}.unavailable")


# --- intake --------------------------------------------------------------------

async def _received(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, *_ = await load(db, run_id, RunState.RECEIVED)
        run.state = RunState.VALIDATING
        await set_step(db, run, "intake", "running", "Checking the enquiry")


async def _validating(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, _, _ = await load(db, run_id, RunState.VALIDATING)
        if run.source == "email":
            email = await db.get_one(EmailMessage, run.email_message_id)
            verdict = classify_headers(email)
            if verdict and not run.data.get("forced"):
                category, reason = verdict
                await _ignore_email(db, run, email, category, reason, step="intake")
                return
            message = "Marked as an enquiry by your team" if run.data.get("forced") else "Sender and headers look like a personal email"
        else:
            lead = await lead_of(db, run)
            known = [n for n, v in (("phone", lead.phone), ("email", lead.email)) if v]
            message = f"Contact details validated: {' and '.join(known)}"
        await set_step(db, run, "intake", "completed", message)
        run.state = RunState.EXTRACTING


async def _ignore_email(db: AsyncSession, run: AgentRun, email: EmailMessage, category: str, reason: str, step: str) -> None:
    email.processing_status, email.relevance, email.relevance_reason = "ignored", category, reason[:400]
    await set_step(db, run, step, "completed", f"Not a customer enquiry ({category}): {reason}", type="email.ignored",
                   result={"category": category})
    finish(run, RunState.CLOSED, "Not a customer enquiry")


async def _require_llm(run_id: uuid.UUID, state: RunState, step: str, message: str) -> LLMProvider:
    async with transaction() as db:
        run, *_ = await load(db, run_id, state)
        llm = await get_llm(db, run.workspace_id)
        if llm:
            await set_step(db, run, step, "running", message)
            return llm
        await wait_for_config(db, run, step, "Waiting for a Gemini or Groq API key", state, "ai")
    raise Halt


async def _extracting(run_id: uuid.UUID) -> None:
    llm = await _require_llm(run_id, RunState.EXTRACTING, "extract", "Reading the message for customer details")
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.EXTRACTING)
        if run.email_message_id:
            email = await db.get_one(EmailMessage, run.email_message_id)
            body = strip_quoted(email.body_text)[:8000]
            content = {"from_name": email.from_name, "from_email": email.from_email, "subject": email.subject, "body": body}
        else:
            enquiry = await db.get_one(Enquiry, run.enquiry_id)
            content = {**enquiry.payload, "message": enquiry.message}
    text_seen = "\n".join(str(v) for v in content.values() if v)
    result = await ai.extract(llm, cfg, run.source, content)
    found, notes = ai.grounded_fields(result.value, text_seen)
    x = result.value

    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.EXTRACTING)
        await ai.track_usage(db, ws.id, run.id, "extract", prompts.EXTRACT_VERSION, result)
        if run.email_message_id:
            email = await db.get_one(EmailMessage, run.email_message_id)
            if not run.data.get("forced") and not x.is_business_enquiry and x.category != "complaint":
                await _ignore_email(db, run, email, x.category, x.category_reason, step="extract")
                return
            sender = normalize_email(email.headers.get("reply-to")) or normalize_email(email.from_email)
            found.email, found.enquiry = sender, (body or email.subject)[:5000]
            found.name = found.name or email.from_name
            threaded = await db.scalar(
                select(Lead).join(EmailMessage, EmailMessage.lead_id == Lead.id).where(
                    EmailMessage.workspace_id == ws.id, EmailMessage.thread_id == email.thread_id,
                    EmailMessage.thread_id.is_not(None), EmailMessage.id != email.id, Lead.deleted_at.is_(None)).limit(1))
            lead, created = await upsert_lead(db, ws, "email", found, threaded)
            await add_enquiry(db, lead, "email", f"email:{email.id}", found.enquiry, {"subject": email.subject}, email.id)
            run.lead_id = lead.id
            email.lead_id, email.processing_status = lead.id, "processed"
            email.relevance, email.relevance_reason = x.category, x.category_reason
            await publish(db, ws.id, "lead.created" if created else "lead.matched",
                          f"{lead.public_id} created" if created else f"Matched to existing lead {lead.public_id}",
                          run_id=run.id, lead_id=lead.id, result={"lead": lead.public_id, "duplicate": not created})
        else:
            lead = await lead_of(db, run)
            other = await find_duplicate(db, ws.id, None, found.phone) if found.phone and not lead.phone else None
            if other and other.id != lead.id:
                found.phone = None
            await upsert_lead(db, ws, "website_form", LeadFields(**{**dict(found.items()), "enquiry": None}), lead)
        run.data = {**run.data, "category": x.category}
        captured = [label for label, value in (
            ("name", lead.name), ("email", lead.email), ("phone", lead.phone), ("service", lead.service),
            ("budget", lead.budget), ("location", lead.location)) if value]
        for note in notes:
            await publish(db, ws.id, "extract.rejected", note, status="skipped", run_id=run.id, lead_id=lead.id)
        await set_step(db, run, "extract", "completed", f"Captured {', '.join(captured) or 'no details'}",
                       result={"fields": captured})
        run.state = RunState.ANALYSING


# --- intelligence -----------------------------------------------------------------

async def _analysing(run_id: uuid.UUID) -> None:
    llm = await _require_llm(run_id, RunState.ANALYSING, "analyse", "Reading what the customer wants")
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.ANALYSING)
        lead = await lead_of(db, run)
        rows = (await db.scalars(select(Enquiry.message).where(Enquiry.lead_id == lead.id)
                                 .order_by(Enquiry.created_at.desc()).limit(5))).all()
        facts = {"name": lead.name, "service": lead.service, "budget": lead.budget, "location": lead.location,
                 "preferred_contact_time": lead.preferred_contact_time, "has_phone": bool(lead.phone),
                 "has_email": bool(lead.email), "asked_for_call": bool(lead.phone and run.source == "website_form")}
    result = await ai.analyse(llm, cfg, facts, [m[:4000] for m in reversed(rows)])
    a = result.value

    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.ANALYSING)
        lead = await lead_of(db, run)
        await ai.track_usage(db, ws.id, run.id, "analyse", prompts.ANALYSE_VERSION, result)
        await set_step(db, run, "analyse", "completed", f"Intent: {a.intent.replace('_', ' ')}",
                       result={"intent": a.intent, "model": result.model, "latency_ms": result.latency_ms})
        decision = ai.decide(a, has_contact=bool(lead.email or lead.phone), complaint=run.data.get("category") == "complaint")
        db.add(LeadAnalysis(
            workspace_id=ws.id, lead_id=lead.id, run_id=run.id, temperature=decision.temperature,
            model_temperature=a.lead_temperature, confidence=a.confidence, intent=a.intent, summary=a.summary,
            missing_information=a.missing_information, recommended_action=decision.action, call_brief=a.call_brief,
            explanation=a.explanation, policy_notes=decision.notes, provider=result.provider, model=result.model,
            prompt_version=prompts.ANALYSE_VERSION))
        lead.temperature, lead.intent, lead.summary = decision.temperature, a.intent, a.summary
        label = decision.temperature.replace("_", " ").lower()
        await set_step(db, run, "classify", "completed", f"Classified as {label} at {a.confidence:.0%} confidence",
                       type="lead.classified", detail="; ".join(decision.notes) or None,
                       result={"temperature": decision.temperature, "confidence": a.confidence, "notes": decision.notes})
        run.data = {**run.data, "action": decision.action}
        if decision.action == "CALL_IF_ELIGIBLE":
            await set_step(db, run, "brief", "completed", "Call brief prepared")
            lead.status = "qualified"
        run.state = RunState.QUALIFIED


async def _qualified(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, _, cfg = await load(db, run_id, RunState.QUALIFIED)
        lead = await lead_of(db, run)
        action = run.data.get("action")
        if action == "CALL_IF_ELIGIBLE":
            run.state = RunState.CHECKING_CALL_ELIGIBILITY
        elif action == "HUMAN_REVIEW":
            await _hand_over(db, run, lead, cfg, "review", "The enquiry needs a person's judgement", RunState.HUMAN_REVIEW)
        elif action == "SEND_INFORMATION":
            await create_follow_up(db, lead, "Send information about the enquiry",
                                   datetime.now(UTC) + timedelta(hours=24), run_id=run.id)
            finish(run, RunState.FOLLOW_UP_REQUIRED, "A follow-up was scheduled instead")
        else:
            lead.next_action = "No action needed"
            finish(run, RunState.CLOSED, "No action needed")
            await publish(db, run.workspace_id, "run.closed", "Closed: no action needed", run_id=run.id, lead_id=lead.id)


async def _hand_over(db: AsyncSession, run: AgentRun, lead: Lead, cfg: WorkspaceSettings, code: str, reason: str,
                     state: RunState = RunState.HUMAN_HANDOVER, call: VoiceCall | None = None,
                     action: str | None = None) -> None:
    await create_handover(db, run, lead, cfg, code, reason, call, action)
    await set_step(db, run, "handover", "completed", reason, silent=True)
    finish(run, state, "Went to a person instead")


# --- voice --------------------------------------------------------------------------

async def _check_eligibility(run_id: uuid.UUID) -> datetime | None:
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.CHECKING_CALL_ELIGIBILITY)
        lead = await lead_of(db, run)
        voice = await get_voice(db, ws.id)
        e = await check_eligibility(db, run, lead, cfg, voice)
        result = {"checks": e.checks}
        if e.verdict == "eligible":
            attempt = 1 + (await db.scalar(select(func.count()).select_from(VoiceCall).where(VoiceCall.run_id == run.id)) or 0)
            brief = await db.scalar(select(LeadAnalysis.call_brief).where(LeadAnalysis.lead_id == lead.id)
                                    .order_by(LeadAnalysis.created_at.desc()).limit(1))
            await set_step(db, run, "eligibility", "completed", "Eligible: every calling check passed",
                           type="call.eligible", result=result)
            call = VoiceCall(workspace_id=ws.id, lead_id=lead.id, run_id=run.id, attempt_number=attempt,
                             idempotency_key=f"{run.id}:{attempt}", provider=voice.name, phone=lead.phone or "",
                             status=CallStatus.QUEUED, brief=brief or "Confirm what the customer needs and when to follow up.")
            db.add(call)
            await db.flush()
            db.add(CallEvent(workspace_id=ws.id, call_id=call.id, type="created", message="Call request created"))
            run.data = {**run.data, "call_id": str(call.id)}
            run.state, run.wait_reason = RunState.CALL_QUEUED, None
            await set_step(db, run, "call", "running", f"Call request created (attempt {attempt})", type="call.queued",
                           result={"call_id": str(call.id)})
        elif e.verdict == "ineligible":
            await set_step(db, run, "eligibility", "completed", f"Not eligible for a call: {e.reason}",
                           type="call.not_eligible", result=result)
            await _hand_over(db, run, lead, cfg, e.reason_code, e.reason, RunState.HUMAN_REVIEW)
        elif e.verdict == "needs_config":
            await set_step(db, run, "eligibility", "completed", "Customer can be called", result=result)
            await wait_for_config(db, run, "call", e.reason, RunState.CHECKING_CALL_ELIGIBILITY, "voice")
        elif e.verdict == "needs_approval":
            run.state, run.resume_state = RunState.WAITING_FOR_APPROVAL, RunState.CHECKING_CALL_ELIGIBILITY
            run.wait_reason = e.reason
            await set_step(db, run, "eligibility", "completed", "Customer can be called", result=result)
            await set_step(db, run, "call", "waiting_approval", e.reason, type="call.needs_approval")
        else:
            run.wait_reason = f"{e.reason}. Resumes automatically"
            await set_step(db, run, "eligibility", "waiting", run.wait_reason, type="call.scheduled",
                           result={**result, "resumes_at": e.retry_at.isoformat() if e.retry_at else None})
            return e.retry_at
    return None


async def _call_queued(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, *_ = await load(db, run_id, RunState.CALL_QUEUED)
        run.state = RunState.CALL_INITIATING


async def _initiate_call(run_id: uuid.UUID) -> None:
    """At-most-once dialling.

    `initiating` is committed before the request leaves. If this handler ever starts
    and finds that status, an earlier attempt died with its outcome unknown, so a
    person decides. It is never dialled again automatically.
    """
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.CALL_INITIATING)
        lead = await lead_of(db, run)
        call = await db.get_one(VoiceCall, uuid.UUID(run.data["call_id"]), with_for_update=True)
        if call.status == CallStatus.INITIATING:
            await _unknown_call(db, run, lead, cfg, call, "The app stopped while placing this call")
            return
        voice = await get_voice(db, ws.id)
        if call.status != CallStatus.QUEUED or voice.problem or await is_suppressed(db, ws.id, call.phone):
            call.status, call.error = CallStatus.CANCELLED, "Conditions changed before dialling"
            run.state = RunState.CHECKING_CALL_ELIGIBILITY
            await set_step(db, run, "call", "pending", "Conditions changed before dialling. Checking again")
            return
        call.status, call.initiated_at = CallStatus.INITIATING, datetime.now(UTC)
        request = CallRequest(
            call_id=str(call.id), to_phone=call.phone, customer_name=lead.name or "", business_name=cfg.business_name,
            opening_line=opening_line(cfg, lead.name), brief=call.brief, enquiry_summary=lead.summary or "",
            approved_information=cfg.approved_information,
            webhook_url=voice.provider.webhook_url(get_settings().backend_url, str(call.id)))
        await set_step(db, run, "call", "running", f"Calling {mask_phone(call.phone)}", type="call.requested",
                       result={"call_id": str(call.id)})
    error: VoiceError | None = None
    provider_id = None
    try:
        provider_id = await voice.provider.initiate_call(request)
    except VoiceError as exc:
        error = exc

    async with transaction() as db:
        run = await lock_run(db, run_id)
        call = await db.get_one(VoiceCall, uuid.UUID(request.call_id), with_for_update=True)
        lead = await lead_of(db, run)
        if provider_id:
            call.provider_call_id = call.provider_call_id or provider_id
            db.add(CallEvent(workspace_id=ws.id, call_id=call.id, type="accepted", message="Sarvam accepted the call"))
            if call.status != CallStatus.INITIATING:
                return  # the result webhook overtook this response
            call.status, run.state = CallStatus.ACCEPTED, RunState.CALL_IN_PROGRESS
            await set_step(db, run, "call", "running", "Sarvam accepted the call. Waiting for the result",
                           type="call.accepted", result={"call_id": str(call.id)})
            await jobs.enqueue(db, "call.reconcile", {"call_id": str(call.id)}, workspace_id=ws.id,
                               run_at=datetime.now(UTC) + RECONCILE_AFTER, dedupe_key=f"reconcile:{call.id}")
        elif isinstance(error, CallOutcomeUnknown):
            await _unknown_call(db, run, lead, cfg, call, str(error))
        else:
            call.status, call.error, call.ended_at = CallStatus.FAILED, str(error)[:500], datetime.now(UTC)
            db.add(CallEvent(workspace_id=ws.id, call_id=call.id, type="rejected", message=str(error)[:400]))
            await set_step(db, run, "call", "failed", f"The call was not placed: {error}", type="call.failed")
            retry = isinstance(error, CallRejected) and error.retryable and call.attempt_number < cfg.max_call_attempts
            if retry:
                await _schedule_retry(db, run, cfg, "Sarvam was unavailable")
            else:
                await _hand_over(db, run, lead, cfg, "call_failed", f"The call could not be placed: {error}", call=call)


async def _unknown_call(db: AsyncSession, run: AgentRun, lead: Lead, cfg: WorkspaceSettings, call: VoiceCall, why: str) -> None:
    call.status, call.error = CallStatus.UNKNOWN, why[:500]
    db.add(CallEvent(workspace_id=call.workspace_id, call_id=call.id, type="unknown", message=why[:400]))
    await set_step(db, run, "call", "failed", f"{why}. Not redialling automatically", type="call.unknown")
    await _hand_over(db, run, lead, cfg, "call_unknown", "It is unclear whether the call was placed", call=call)


async def _schedule_retry(db: AsyncSession, run: AgentRun, cfg: WorkspaceSettings, why: str) -> None:
    at = datetime.now(UTC) + timedelta(minutes=cfg.retry_minutes)
    run.state = RunState.CHECKING_CALL_ELIGIBILITY
    run.wait_reason = f"{why}. Trying again automatically"
    for key in ("eligibility", "result"):
        await set_step(db, run, key, "pending", "", silent=True)
    await set_step(db, run, "call", "waiting", run.wait_reason, type="call.retry_scheduled",
                   result={"resumes_at": at.isoformat()})
    run.data = {**run.data, "not_before": at.isoformat()}


# --- outcome --------------------------------------------------------------------------

async def _call_completed(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.CALL_COMPLETED)
        lead = await lead_of(db, run)
        call = await db.get_one(VoiceCall, uuid.UUID(run.data["call_id"]))
        await set_step(db, run, "result", "running", "Reading the call result")
        if call.status == CallStatus.COMPLETED:
            lead.status = "contacted"
            run.state = RunState.OUTCOME_ANALYSIS
            return
        label = call.status.replace("_", " ")
        await set_step(db, run, "result", "completed", f"Call result: {label}")
        if call.status in (CallStatus.NO_ANSWER, CallStatus.BUSY) and call.attempt_number < cfg.max_call_attempts:
            await _schedule_retry(db, run, cfg, f"Call ended: {label}")
            return
        why = call.error or f"{call.attempt_number} attempt(s), last result: {label}"
        await _hand_over(db, run, lead, cfg, "call_failed", f"The customer was not reached. {why}"[:400], call=call)


async def _outcome(run_id: uuid.UUID) -> None:
    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.OUTCOME_ANALYSIS)
        lead = await lead_of(db, run)
        call = await db.get_one(VoiceCall, uuid.UUID(run.data["call_id"]))
        saved = await db.scalar(select(CallTranscript).where(CallTranscript.call_id == call.id))
        voice, llm = await get_voice(db, ws.id), await get_llm(db, ws.id)
    turns = saved.turns if saved else []
    if not turns and call.interaction_id and voice.provider:
        try:
            turns = (await voice.provider.get_call_logs(call.interaction_id)).transcript
        except VoiceError as exc:
            log.warning("transcript fetch failed: %s", exc, extra={"run_id": str(run_id)})
    opted_out = ai.customer_opted_out(turns)
    result = None
    if turns and llm:
        result = await ai.analyse_call(llm, cfg, lead.enquiry or "", turns, run.data.get("agent_variables", {}))

    async with transaction() as db:
        run, ws, cfg = await load(db, run_id, RunState.OUTCOME_ANALYSIS)
        lead = await lead_of(db, run)
        call = await db.get_one(VoiceCall, call.id, with_for_update=True)
        if turns and not saved:
            db.add(CallTranscript(workspace_id=ws.id, call_id=call.id, turns=turns))
            call.transcript_available = True
        if opted_out or (result and result.value.asked_not_to_be_called):
            await suppress(db, ws.id, call.phone, "Asked not to be called during a call")
            call.outcome = "opted_out"
            lead.next_action = "Do not call this customer"
            await set_step(db, run, "result", "completed", "The customer asked not to be called. Number added to opt-outs",
                           type="customer.opted_out")
            finish(run, RunState.CLOSED, "The customer opted out")
            return
        if not result:
            why = "No transcript was available" if not turns else "No AI provider is configured"
            await set_step(db, run, "result", "completed", f"Call finished. {why}, so a person should review it")
            await _hand_over(db, run, lead, cfg, "review", f"The call finished but could not be analysed. {why}", call=call)
            return
        o = result.value
        await ai.track_usage(db, ws.id, run.id, "outcome", prompts.OUTCOME_VERSION, result)
        call.outcome_summary = o.model_dump()
        call.outcome = {"strong": "interested", "some": "some_interest", "none": "not_interested"}.get(o.interest, "unclear")
        await set_step(db, run, "result", "completed", f"Call analysed: {call.outcome.replace('_', ' ')}",
                       type="call.analysed", detail=o.summary, result={"outcome": call.outcome})
        for hit, code, reason in (
            (o.complaint_or_sensitive, "complaint", "The customer raised a complaint or sensitive matter"),
            (o.wants_human, "wants_human", "The customer asked to speak to a person"),
            (o.callback_requested, "callback", "The customer asked for a callback" + (f": {o.callback_time}" if o.callback_time else "")),
            (o.interest == "strong", "strong_interest", "The customer is strongly interested"),
            (o.unanswered_question, "unanswered", "The assistant could not answer a question"),
            (o.interest == "unclear", "review", "The customer's interest is unclear")):
            if hit:
                await _hand_over(db, run, lead, cfg, code, reason, call=call, action=o.next_action)
                return
        if o.interest == "some":
            await create_follow_up(db, lead, o.next_action or "Follow up after the call",
                                   datetime.now(UTC) + timedelta(days=2), note=o.summary, run_id=run.id)
            finish(run, RunState.FOLLOW_UP_REQUIRED, "A follow-up was scheduled instead")
        else:
            lead.status, lead.next_action = "closed", "Not interested"
            finish(run, RunState.CLOSED, "The customer is not interested")
            await publish(db, ws.id, "run.closed", "Closed: the customer is not interested", run_id=run.id, lead_id=lead.id)


async def suppress(db: AsyncSession, workspace_id: uuid.UUID, phone: str, reason: str) -> None:
    if not await is_suppressed(db, workspace_id, phone):
        db.add(Suppression(workspace_id=workspace_id, phone=phone, reason=reason))
        await db.flush()


# --- driver ---------------------------------------------------------------------------

HANDLERS: dict[str, Callable[[uuid.UUID], Awaitable[datetime | None]]] = {
    RunState.RECEIVED: _received,
    RunState.VALIDATING: _validating,
    RunState.EXTRACTING: _extracting,
    RunState.ANALYSING: _analysing,
    RunState.QUALIFIED: _qualified,
    RunState.CHECKING_CALL_ELIGIBILITY: _check_eligibility,
    RunState.CALL_QUEUED: _call_queued,
    RunState.CALL_INITIATING: _initiate_call,
    RunState.CALL_COMPLETED: _call_completed,
    RunState.OUTCOME_ANALYSIS: _outcome,
}
STEP_OF = {RunState.EXTRACTING: "extract", RunState.ANALYSING: "analyse", RunState.OUTCOME_ANALYSIS: "result",
           RunState.CHECKING_CALL_ELIGIBILITY: "eligibility", RunState.CALL_INITIATING: "call",
           RunState.CALL_QUEUED: "call", RunState.CALL_COMPLETED: "result", RunState.QUALIFIED: "brief"}


async def advance(run_id: uuid.UUID) -> None:
    """Runs a workflow as far as it can go right now."""
    async with run_lock(f"run:{run_id}") as got:
        if not got:
            async with transaction() as db:
                run = await db.get(AgentRun, run_id)
                if run:
                    await jobs.enqueue_run(db, run_id, run.workspace_id, datetime.now(UTC) + timedelta(seconds=3))
            return
        while True:
            async with transaction() as db:
                run = await db.get(AgentRun, run_id)
                if run is None or run.paused or run.state not in HANDLERS:
                    return
                state, workspace_id = run.state, run.workspace_id
                not_before = run.data.get("not_before")
                if not_before and datetime.fromisoformat(not_before) > datetime.now(UTC):
                    await jobs.enqueue_run(db, run_id, workspace_id, datetime.fromisoformat(not_before))
                    return
            try:
                resume_at = await HANDLERS[state](run_id)
            except Halt:
                return
            except LLMError as exc:
                if await _llm_failed(run_id, RunState(state), exc):
                    return
                continue
            except Exception as exc:
                log.exception("workflow step crashed", extra={"run_id": str(run_id)})
                await _fail(run_id, RunState(state), f"Unexpected error in the {state.lower().replace('_', ' ')} step ({type(exc).__name__})")
                return
            if resume_at:
                async with transaction() as db:
                    await jobs.enqueue_run(db, run_id, workspace_id, resume_at)
                return


async def _llm_failed(run_id: uuid.UUID, state: RunState, exc: LLMError) -> bool:
    """Returns True when the run should stop for now."""
    step = STEP_OF.get(state, "analyse")
    async with transaction() as db:
        run = await lock_run(db, run_id)
        if run.paused or run.state != state:
            return True
        if exc.auth:
            await wait_for_config(db, run, step, f"{exc} Update it in Integrations", state, "ai")
            return True
        tries = run.data.get("retries", {}).get(state, 0)
        if exc.retryable and tries < len(RETRY_DELAYS):
            run.data = {**run.data, "retries": {**run.data.get("retries", {}), state: tries + 1}}
            at = datetime.now(UTC) + RETRY_DELAYS[tries]
            await set_step(db, run, step, "waiting", f"{exc} Trying again shortly", type="ai.retry_scheduled",
                           result={"resumes_at": at.isoformat()})
            await jobs.enqueue_run(db, run.id, run.workspace_id, at)
            return True
    await _fail(run_id, state, str(exc))
    return True


async def _fail(run_id: uuid.UUID, state: RunState, message: str) -> None:
    """Records the real failure and makes sure a person still sees the lead."""
    step = STEP_OF.get(state, "intake")
    async with transaction() as db:
        run = await lock_run(db, run_id)
        if run.state in TERMINAL_STATES:
            return
        ws = await db.get_one(Workspace, run.workspace_id)
        run.error, run.resume_state = message[:500], state
        await set_step(db, run, step, "failed", message, type="run.failed")
        if run.email_message_id and not run.lead_id:
            email = await db.get_one(EmailMessage, run.email_message_id)
            email.processing_status, email.relevance_reason = "failed", message[:400]
        if run.lead_id:
            lead = await lead_of(db, run)
            lead.temperature = lead.temperature or "NEEDS_REVIEW"
            await create_handover(db, run, lead, WorkspaceSettings.model_validate(ws.settings), "ai_failed", message[:400])
            await set_step(db, run, "handover", "completed", "Handed to your team", silent=True)
        finish(run, RunState.FAILED, "Stopped by an earlier failure")


async def resume_waiting(db: AsyncSession, workspace_id: uuid.UUID, missing: str) -> int:
    """Called when a provider becomes available. Old enquiries still stop for approval before any call."""
    runs = (await db.scalars(select(AgentRun).where(
        AgentRun.workspace_id == workspace_id, AgentRun.state == RunState.WAITING_FOR_CONFIGURATION,
        AgentRun.paused.is_(False), AgentRun.data["missing"].astext == missing).with_for_update())).all()
    for run in runs:
        await resume(db, run, "Provider configured. Continuing")
    return len(runs)


async def resume_configured() -> None:
    """Keys added to the environment arrive with a restart, so the worker looks for work that was waiting on them."""
    async with transaction() as db:
        waiting = (await db.execute(select(AgentRun.workspace_id, AgentRun.data["missing"].astext).where(
            AgentRun.state == RunState.WAITING_FOR_CONFIGURATION, AgentRun.paused.is_(False)).distinct())).all()
        for workspace_id, missing in waiting:
            ready = await get_llm(db, workspace_id) if missing == "ai" else not (await get_voice(db, workspace_id)).problem
            if ready:
                await resume_waiting(db, workspace_id, missing)


async def resume(db: AsyncSession, run: AgentRun, message: str) -> None:
    if run.state in (RunState.WAITING_FOR_CONFIGURATION, RunState.WAITING_FOR_APPROVAL) and run.resume_state:
        run.state = run.resume_state
        if run.state == RunState.CHECKING_CALL_ELIGIBILITY:
            await set_step(db, run, "call", "pending", "", silent=True)
    run.wait_reason = None
    await publish(db, run.workspace_id, "run.resumed", message, status="running", run_id=run.id, lead_id=run.lead_id)
    await jobs.enqueue_run(db, run.id, run.workspace_id)

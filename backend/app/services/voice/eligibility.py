"""Every condition that must hold before a phone rings. Pure rules, no model input."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import ACTIVE_CALLS, AgentRun, CallStatus, Lead, Suppression, VoiceCall
from app.schemas.settings import WorkspaceSettings
from app.services.lead_intake.service import latest_consent, normalize_phone
from app.services.provider_config import VoiceSetup

Verdict = Literal["eligible", "ineligible", "needs_config", "needs_approval", "later"]


@dataclass(slots=True)
class Eligibility:
    verdict: Verdict
    reason: str
    reason_code: str = ""
    checks: list[dict[str, str | bool]] = field(default_factory=list)
    retry_at: datetime | None = None


def next_call_time(ws: WorkspaceSettings, now: datetime) -> datetime | None:
    """None if calling is allowed right now, otherwise when the window next opens."""
    local = now.astimezone(ZoneInfo(ws.timezone))
    if local.weekday() in ws.call_days and ws.call_start <= local.time() < ws.call_end:
        return None
    for days in range(8):
        opening = datetime.combine(local.date() + timedelta(days=days), ws.call_start, local.tzinfo)
        if opening > local and opening.weekday() in ws.call_days:
            return opening.astimezone(UTC)
    raise AssertionError("call_days is never empty")


async def is_suppressed(db: AsyncSession, workspace_id: uuid.UUID, phone: str) -> bool:
    return bool(await db.scalar(select(Suppression.id).where(Suppression.workspace_id == workspace_id,
                                                             Suppression.phone == phone)))


async def check_eligibility(db: AsyncSession, run: AgentRun, lead: Lead, ws: WorkspaceSettings, voice: VoiceSetup,
                            now: datetime | None = None) -> Eligibility:
    now = now or datetime.now(UTC)
    checks: list[dict[str, str | bool]] = []

    def check(label: str, ok: bool, detail: str) -> bool:
        checks.append({"label": label, "ok": ok, "detail": detail})
        return ok

    def verdict(v: Verdict, reason: str, code: str = "", retry_at: datetime | None = None) -> Eligibility:
        return Eligibility(v, reason, code, checks, retry_at)

    if not check("Phone number", bool(lead.phone) and normalize_phone(lead.phone) == lead.phone,
                 "Valid number" if lead.phone else "No phone number on record"):
        return verdict("ineligible", "The customer's phone number is missing", "missing_phone")

    consent = await latest_consent(db, lead)
    if not check("Consent to call", bool(consent and consent.granted),
                 f"Recorded {consent.created_at:%d %b %Y}" if consent and consent.granted
                 else "The customer declined calls" if consent else "No recorded consent for this number"):
        return verdict("ineligible", "The customer has not consented to a call", "no_consent")

    if not check("Opt-out list", not await is_suppressed(db, lead.workspace_id, lead.phone or ""), "Checked against opt-outs"):
        return verdict("ineligible", "This number has opted out of calls", "opted_out")

    recent = await db.scalar(select(func.count()).select_from(VoiceCall).where(
        VoiceCall.lead_id == lead.id, VoiceCall.run_id != run.id, VoiceCall.created_at > now - timedelta(hours=24),
        VoiceCall.status.in_([*ACTIVE_CALLS, CallStatus.COMPLETED, CallStatus.UNKNOWN])))
    if not check("No recent call", not recent, "Not called in the last 24 hours" if not recent
                 else "Already called in the last 24 hours"):
        return verdict("ineligible", "This customer was already called in the last 24 hours", "recently_called")

    if not check("Voice provider", voice.problem is None, voice.problem or f"{voice.name.title()} is ready"):
        return verdict("needs_config", voice.problem or "")

    if lead.is_demo:
        check("Real customer", False, "Demo leads are never dialled")
        return verdict("ineligible", "Demo leads are never dialled", "demo_lead")

    stale = run.created_at < now - timedelta(hours=ws.stale_hours)
    if not run.approved and (not ws.auto_call or stale):
        reason = (f"This enquiry is more than {ws.stale_hours} hours old. Approve the call to continue." if stale
                  else "Calls need approval in this workspace")
        check("Approval", False, reason)
        return verdict("needs_approval", reason)

    opens = next_call_time(ws, now)
    if not check("Calling hours", opens is None, f"{ws.call_start:%H:%M} to {ws.call_end:%H:%M}, {ws.timezone}"):
        return verdict("later", "Outside calling hours", retry_at=opens)
    return verdict("eligible", "All checks passed")


def opening_line(ws: WorkspaceSettings, name: str | None) -> str:
    """Set by us, not the model, so the AI always identifies itself first."""
    business = ws.business_name or "our team"
    recorded = " This call may be recorded." if ws.recordings_enabled else ""
    return (f"Hello{' ' + name if name else ''}, I am an AI assistant calling from {business} about the enquiry you sent us."
            f"{recorded} Is this a good time to talk?")

"""Lead intake: normalise, deduplicate, create or update."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

import phonenumbers
from email_validator import EmailNotValidError, validate_email
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import ConsentRecord, Enquiry, Lead, Workspace
from app.events.publisher import lock_workspace

CONSENT_WORDING = ("I agree to receive a follow-up call about this enquiry. "
                   "The call may be made by an AI assistant.")


def normalize_phone(raw: str | None, region: str = "IN") -> str | None:
    if not raw:
        return None
    try:
        number = phonenumbers.parse(raw, region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(number):
        return None
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return validate_email(raw.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def mask_phone(phone: str | None) -> str | None:
    return f"{phone[:3]} ••••• ••{phone[-3:]}" if phone else None


def appears_in(value: str, source: str) -> bool:
    """Whether a phone number's digits really occur in the text the model read."""
    digits = re.sub(r"\D", "", value)[-10:]
    joined = re.sub(r"(?<=\d)[\s\-().]+(?=\d)", "", source)
    return len(digits) >= 8 and digits in joined


@dataclass(slots=True)
class LeadFields:
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    service: str | None = None
    budget: str | None = None
    location: str | None = None
    preferred_contact_time: str | None = None
    enquiry: str | None = None

    def items(self) -> list[tuple[str, Any]]:
        return [(k, getattr(self, k)) for k in self.__slots__]


async def find_duplicate(db: AsyncSession, workspace_id: uuid.UUID, email: str | None, phone: str | None) -> Lead | None:
    keys = [c for c in ((Lead.email == email) if email else None, (Lead.phone == phone) if phone else None) if c is not None]
    if not keys:
        return None
    return await db.scalar(select(Lead).where(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), or_(*keys))
                           .order_by(Lead.created_at).limit(1))


async def upsert_lead(db: AsyncSession, workspace: Workspace, source: str, fields: LeadFields,
                      existing: Lead | None = None) -> tuple[Lead, bool]:
    """Returns (lead, created). Holds the workspace lock so parallel submissions cannot both create.

    A match only fills blanks. Contact details already on file are never replaced
    by an unverified submission, or anyone could redirect a lead's calls.
    """
    await lock_workspace(db, workspace.id)
    lead = existing or await find_duplicate(db, workspace.id, fields.email, fields.phone)
    if lead:
        for key, value in fields.items():
            if value and (key == "enquiry" or not getattr(lead, key)):
                setattr(lead, key, value)
        if lead.status in ("closed", "lost"):
            lead.status = "new"
        await db.flush()
        return lead, False
    number = await db.scalar(update(Workspace).where(Workspace.id == workspace.id)
                             .values(lead_counter=Workspace.lead_counter + 1).returning(Workspace.lead_counter))
    lead = Lead(workspace_id=workspace.id, number=number, source=source, is_demo=workspace.is_demo, **dict(fields.items()))
    db.add(lead)
    await db.flush()
    return lead, True


async def add_enquiry(db: AsyncSession, lead: Lead, source: str, key: str, message: str, payload: dict[str, Any],
                      email_message_id: uuid.UUID | None = None) -> Enquiry:
    enquiry = Enquiry(workspace_id=lead.workspace_id, lead_id=lead.id, source=source, idempotency_key=key,
                      message=message, payload=payload, email_message_id=email_message_id)
    db.add(enquiry)
    await db.flush()
    return enquiry


async def record_consent(db: AsyncSession, lead: Lead, phone: str, granted: bool, method: str, wording: str,
                         **extra: Any) -> None:
    db.add(ConsentRecord(workspace_id=lead.workspace_id, lead_id=lead.id, phone=phone, granted=granted,
                         method=method, wording=wording, **extra))
    await db.flush()


async def latest_consent(db: AsyncSession, lead: Lead) -> ConsentRecord | None:
    if not lead.phone:
        return None
    return await db.scalar(select(ConsentRecord).where(ConsentRecord.lead_id == lead.id, ConsentRecord.phone == lead.phone)
                           .order_by(ConsentRecord.created_at.desc()).limit(1))

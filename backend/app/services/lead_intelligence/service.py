"""Lead intelligence: model calls, usage tracking and the rules applied to what comes back."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import LlmUsage
from app.providers.llm.base import LLMProvider, LLMResult
from app.schemas.ai import Analysis, CallOutcome, Extraction
from app.schemas.settings import WorkspaceSettings
from app.services.lead_intake.service import LeadFields, appears_in, normalize_phone
from app.services.lead_intelligence import prompts

MIN_CONFIDENCE = 0.6
OPT_OUT = re.compile(
    r"(do ?n[o']?t|do not|stop|never|please no) (ever )?(call|calling|phone|contact)|remove my (number|name)|"
    r"not call (me )?again|(call|phone) mat (kar|ki)|mat (call|phone) kar", re.I)


def business_context(ws: WorkspaceSettings) -> dict[str, Any]:
    return {"name": ws.business_name, "description": ws.business_description, "services": ws.services,
            "approved_information": ws.approved_information}


async def extract(llm: LLMProvider, ws: WorkspaceSettings, source: str, content: dict[str, Any]) -> LLMResult[Extraction]:
    return await llm.generate(system=prompts.EXTRACT, schema=Extraction,
                              content=prompts.document(business_context(ws), content, channel=source))


async def analyse(llm: LLMProvider, ws: WorkspaceSettings, lead: dict[str, Any], messages: list[str]) -> LLMResult[Analysis]:
    return await llm.generate(system=prompts.ANALYSE, schema=Analysis,
                              content=prompts.document(business_context(ws), {"lead": lead, "messages": messages}))


async def analyse_call(llm: LLMProvider, ws: WorkspaceSettings, enquiry: str, transcript: list[dict[str, str]],
                       variables: dict[str, Any]) -> LLMResult[CallOutcome]:
    return await llm.generate(system=prompts.OUTCOME, schema=CallOutcome, content=prompts.document(
        business_context(ws), {"original_enquiry": enquiry, "transcript": transcript, "agent_variables": variables}))


async def track_usage(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID, purpose: str, version: str,
                      r: LLMResult[BaseModel]) -> None:
    db.add(LlmUsage(workspace_id=workspace_id, run_id=run_id, purpose=purpose, model=r.model, prompt_version=version,
                    input_tokens=r.input_tokens, output_tokens=r.output_tokens, cost_usd=r.cost_usd,
                    latency_ms=r.latency_ms, attempts=r.attempts))


def grounded_fields(x: Extraction, source_text: str) -> tuple[LeadFields, list[str]]:
    """Drops contact details the source text does not contain."""
    notes: list[str] = []
    phone = normalize_phone(x.phone)
    if x.phone and not (phone and appears_in(x.phone, source_text)):
        notes.append("Ignored a phone number that is invalid or not present in the message")
        phone = None
    name = x.name
    if name and not all(part.lower() in source_text.lower() for part in name.split()):
        notes.append("Ignored a name that is not present in the message")
        name = None
    return LeadFields(name=name, phone=phone, service=x.service, budget=x.budget, location=x.location,
                      preferred_contact_time=x.preferred_contact_time), notes


@dataclass(slots=True)
class Decision:
    temperature: str
    action: str
    notes: list[str]


def decide(a: Analysis, *, has_contact: bool, complaint: bool) -> Decision:
    """Deterministic rules on top of the model's opinion. They can lower its verdict, never raise it."""
    temperature, action, notes = a.lead_temperature, a.recommended_action, []
    if a.confidence < MIN_CONFIDENCE and temperature != "NEEDS_REVIEW":
        temperature = "NEEDS_REVIEW"
        notes.append(f"Confidence {a.confidence:.0%} is below the {MIN_CONFIDENCE:.0%} minimum")
    if complaint and temperature != "NEEDS_REVIEW":
        temperature = "NEEDS_REVIEW"
        notes.append("Complaints always go to a person")
    if not has_contact and temperature != "NEEDS_REVIEW":
        temperature = "NEEDS_REVIEW"
        notes.append("No usable email address or phone number")
    if temperature == "NEEDS_REVIEW":
        action = "HUMAN_REVIEW"
    elif temperature == "COLD" and action == "CALL_IF_ELIGIBLE":
        action = "SEND_INFORMATION"
        notes.append("Cold leads are followed up without a call")
    return Decision(temperature, action, notes)


def customer_opted_out(transcript: list[dict[str, str]]) -> bool:
    return any(t["role"] == "customer" and OPT_OUT.search(t["text"]) for t in transcript)

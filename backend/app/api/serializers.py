from __future__ import annotations

from typing import Any

from app.database import models as m
from app.schemas.ai import CallOutcome
from app.services.lead_intake.service import mask_phone
from app.services.orchestration.steps import STEPS


def iso(v: Any) -> str | None:
    return v.isoformat() if v else None


def sid(v: Any) -> str | None:
    return str(v) if v else None


def lead(x: m.Lead, **extra: Any) -> dict[str, Any]:
    return {"id": str(x.id), "public_id": x.public_id, "name": x.name, "email": x.email, "phone": x.phone,
            "source": x.source, "service": x.service, "budget": x.budget, "location": x.location,
            "preferred_contact_time": x.preferred_contact_time, "enquiry": x.enquiry, "intent": x.intent,
            "temperature": x.temperature, "summary": x.summary, "next_action": x.next_action, "status": x.status,
            "owner_id": sid(x.owner_id), "is_demo": x.is_demo, "created_at": iso(x.created_at), **extra}


def run(x: m.AgentRun, lead_row: m.Lead | None = None) -> dict[str, Any]:
    return {"id": str(x.id), "lead_id": sid(x.lead_id), "lead": lead_row.public_id if lead_row else None,
            "lead_name": lead_row.name if lead_row else None, "temperature": lead_row.temperature if lead_row else None,
            "source": x.source, "title": x.title, "state": x.state, "paused": x.paused, "wait_reason": x.wait_reason,
            "error": x.error, "steps": [{"key": k, "label": label, **x.steps.get(k, {"status": "pending"})} for k, label in STEPS],
            "created_at": iso(x.created_at), "finished_at": iso(x.finished_at)}


def email(x: m.EmailMessage, lead_row: m.Lead | None = None, full: bool = False) -> dict[str, Any]:
    out = {"id": str(x.id), "from_name": x.from_name, "from_email": x.from_email, "subject": x.subject, "snippet": x.snippet,
           "received_at": iso(x.received_at), "is_read": x.is_read, "processing_status": x.processing_status,
           "relevance": x.relevance, "relevance_reason": x.relevance_reason, "lead_id": sid(x.lead_id), "is_demo": x.is_demo,
           "lead": lead_row.public_id if lead_row else None, "temperature": lead_row.temperature if lead_row else None,
           "has_attachments": bool(x.attachments)}
    if full:
        out |= {"body_text": x.body_text, "recipients": x.recipients, "attachments": x.attachments}
    return out


def call(x: m.VoiceCall, lead_row: m.Lead, full: bool = False) -> dict[str, Any]:
    out = {"id": str(x.id), "lead_id": str(x.lead_id), "lead": lead_row.public_id, "lead_name": lead_row.name,
           "phone": mask_phone(x.phone), "provider": x.provider, "provider_call_id": x.provider_call_id, "status": x.status,
           "attempt_number": x.attempt_number, "initiated_at": iso(x.initiated_at), "ended_at": iso(x.ended_at),
           "duration_seconds": x.duration_seconds, "outcome": x.outcome, "error": x.error, "created_at": iso(x.created_at),
           "recording_available": x.recording_available, "transcript_available": x.transcript_available}
    if full:
        summary = CallOutcome.model_validate(x.outcome_summary).model_dump() if x.outcome_summary else None
        out |= {"brief": x.brief, "summary": summary, "run_id": str(x.run_id)}
    return out


def handover(x: m.HumanHandover, lead_row: m.Lead) -> dict[str, Any]:
    return {"id": str(x.id), "lead_id": str(x.lead_id), "lead": lead_row.public_id, "lead_name": lead_row.name,
            "reason": x.reason, "reason_code": x.reason_code, "context": x.context, "recommended_action": x.recommended_action,
            "status": x.status, "assigned_to": sid(x.assigned_to), "due_at": iso(x.due_at), "created_at": iso(x.created_at)}


def follow_up(x: m.FollowUp, lead_row: m.Lead) -> dict[str, Any]:
    return {"id": str(x.id), "lead_id": str(x.lead_id), "lead": lead_row.public_id, "lead_name": lead_row.name,
            "temperature": lead_row.temperature, "title": x.title, "note": x.note, "due_at": iso(x.due_at), "status": x.status, "assignee_id": sid(x.assignee_id),
            "completed_at": iso(x.completed_at)}


def analysis(x: m.LeadAnalysis) -> dict[str, Any]:
    return {"temperature": x.temperature, "model_temperature": x.model_temperature, "confidence": x.confidence,
            "intent": x.intent, "summary": x.summary, "missing_information": x.missing_information,
            "recommended_action": x.recommended_action, "call_brief": x.call_brief, "explanation": x.explanation,
            "policy_notes": x.policy_notes, "provider": x.provider, "model": x.model, "prompt_version": x.prompt_version,
            "created_at": iso(x.created_at)}

"""Reads one message with the real AI and rules, and saves nothing. Powers "Try it" on the home page."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.permissions import check_csrf
from app.core.ratelimit import client_ip, limit
from app.providers.llm.base import LLMError
from app.schemas.settings import WorkspaceSettings
from app.services.lead_intelligence import service as ai
from app.services.provider_config import environment_llm

router = APIRouter(tags=["playground"])
BUSINESS = WorkspaceSettings(business_name="A local business",
                             business_description="Sells the product or service this customer is asking about.")

TIME_LIMIT = 25  # seconds; the web server drops a request at 30, and the visitor would not learn why


class Message(BaseModel):
    message: str = Field(min_length=10, max_length=1500)


@router.post("/playground")
async def read_message(body: Message, request: Request):
    check_csrf(request)
    llm = environment_llm()
    if not llm:
        raise HTTPException(409, "Add GEMINI_API_KEY or GROQ_API_KEY to the server's .env file to try this.")
    # Every try spends the owner's AI quota.
    await limit(f"playground:{client_ip(request)}", 6)
    await limit("playground:all", 200, 86_400)
    try:
        async with asyncio.timeout(TIME_LIMIT):
            found = await ai.extract(llm, BUSINESS, "website_form", {"message": body.message})
            x = found.value
            fields, _ = ai.grounded_fields(x, body.message)
            details = {"name": fields.name, "phone": fields.phone, "service": x.service, "budget": x.budget, "location": x.location,
                       "timeline": x.timeline}
            out = {"details": details, "category": x.category, "reason": x.category_reason, "provider": found.provider,
                   "model": found.model, "latency_ms": found.latency_ms, "analysis": None}
            if not x.is_business_enquiry and x.category != "complaint":
                return out
            # The details are judged as if a form had supplied contact information, which the real form requires.
            result = await ai.analyse(llm, BUSINESS, {**details, "has_phone": True, "has_email": True}, [body.message])
    except LLMError as exc:
        raise HTTPException(503, f"{exc} Try again in a moment.") from exc
    except TimeoutError as exc:
        raise HTTPException(503, "The AI is busy and did not answer in time. Try again in a minute.") from exc
    a = result.value
    decision = ai.decide(a, has_contact=True, complaint=x.category == "complaint")
    return {**out, "latency_ms": found.latency_ms + result.latency_ms, "provider": result.provider, "model": result.model,
            "analysis": {"temperature": decision.temperature, "action": decision.action, "confidence": a.confidence,
                         "summary": a.summary, "missing_information": a.missing_information, "call_brief": a.call_brief,
                         "notes": decision.notes}}

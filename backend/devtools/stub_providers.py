"""Local stand-ins for Gemini, Groq and Sarvam, for tests only. Never imported by the app.

They speak the vendors' documented HTTP formats, so the real adapters are exercised.
The "AI" here is keyword matching. It proves plumbing, not model quality.

    uvicorn devtools.stub_providers:app --port 8099
    GEMINI_API_BASE_URL=http://localhost:8099/gemini
    SARVAM_API_BASE_URL=http://localhost:8099/sarvam
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict

app = FastAPI(title="Stub providers")


class State:
    def __init__(self) -> None:
        self.gemini: list[Any] = []  # queued replies: a dict to merge into the answer, or an int HTTP status
        self.gemini_requests: list[dict[str, Any]] = []
        self.groq: list[Any] = []  # the same, for Groq
        self.groq_requests: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []
        self.sarvam_status = 200
        self.attempts: dict[str, dict[str, Any]] = {}
        self.auto_webhook: str | None = None  # E2E: send this scenario after each call


state = State()


def reset() -> None:
    state.__init__()


# --- Gemini ----------------------------------------------------------------------------

def _extract(doc: dict[str, Any]) -> dict[str, Any]:
    u = doc["untrusted"]
    body = u.get("body") or u.get("message") or ""
    text = f"{u.get('subject', '')}\n{body}"
    low = text.lower()
    promo = any(w in low for w in ("unsubscribe", "invoice", "webinar", "% off", "seo services"))
    phone = re.search(r"\+?\d[\d\s-]{8,}\d", body)
    budget = re.search(r"₹\s?[\d,.]+\s?(lakh|crore)?", text)
    place = re.search(r"\b(?:in|near) ([A-Z][a-z]+)", text)
    return {"is_business_enquiry": not promo, "category": "spam" if promo else "complaint" if "complain" in low else "enquiry",
            "category_reason": "Promotional content" if promo else "Asks about a property",
            "name": u.get("from_name") or u.get("name"), "phone": phone.group(0) if phone else u.get("phone"),
            "service": "Apartment purchase" if "bhk" in low else None, "budget": budget.group(0) if budget else None,
            "location": place.group(1) if place else None, "timeline": None, "preferred_contact_time": None}


def _analyse(doc: dict[str, Any]) -> dict[str, Any]:
    lead = doc["untrusted"]["lead"]
    text = " ".join(doc["untrusted"]["messages"])
    hot = bool(lead.get("budget"))
    cold = "just browsing" in text.lower()
    return {"lead_temperature": "COLD" if cold else "HOT" if hot else "WARM", "confidence": 0.91 if hot or cold else 0.74,
            "intent": "buy_property", "summary": f"{lead.get('name') or 'The customer'} asks about property. {text[:140]}",
            "missing_information": [k for k, v in (("Budget", lead.get("budget")), ("Location", lead.get("location")),
                                                   ("Purchase timeline", None)) if not v],
            "recommended_action": "CALL_IF_ELIGIBLE", "call_brief": "Confirm the requirement, budget and purchase timeline.",
            "explanation": "The enquiry names a specific need" + (" and a budget." if hot else ".")}


def _outcome(doc: dict[str, Any]) -> dict[str, Any]:
    said = " ".join(t["text"] for t in doc["untrusted"]["transcript"] if t["role"] == "customer").lower()
    human = "person" in said or "human" in said
    return {"interest": "none" if "not interested" in said else "strong" if "visit" in said else "some", "wants_human": human,
            "callback_requested": False, "callback_time": None, "asked_not_to_be_called": False, "complaint_or_sensitive": False,
            "unanswered_question": False, "summary": "The customer confirmed the enquiry and discussed next steps.",
            "collected": ["Wants to buy within three months"], "next_action": "Arrange a site visit"}


@app.get("/gemini/models/{model}")
async def get_model(model: str, x_goog_api_key: str = Header()):
    if x_goog_api_key.startswith("bad"):
        return JSONResponse({"error": {"message": "API key not valid. Please pass a valid API key."}}, 400)
    return {"name": f"models/{model}"}


@app.post("/gemini/models/{model}:generateContent")
async def generate(model: str, body: dict[str, Any], x_goog_api_key: str = Header()):
    state.gemini_requests.append(body)
    queued = state.gemini.pop(0) if state.gemini else {}
    if isinstance(queued, int):
        return JSONResponse({"error": {"message": "stubbed failure"}}, queued)
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    fields = config["responseJsonSchema"]["properties"]
    doc = json.loads(body["contents"][0]["parts"][0]["text"])
    make = _extract if "category" in fields else _analyse if "lead_temperature" in fields else _outcome
    text = queued if isinstance(queued, str) else json.dumps(make(doc) | queued)
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 120, "thoughtsTokenCount": 30}}


# --- Groq ------------------------------------------------------------------------------

def _assert_strict(node: Any) -> None:
    """The rules Groq documents for strict mode."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
        for value in node.values():
            _assert_strict(value)
    elif isinstance(node, list):
        for value in node:
            _assert_strict(value)


@app.get("/groq/models/{model:path}")
async def get_groq_model(model: str, authorization: str = Header()):
    if authorization.startswith("Bearer bad"):
        return JSONResponse({"error": {"message": "Invalid API Key", "type": "invalid_request_error"}}, 401)
    return {"id": model}


@app.post("/groq/chat/completions")
async def groq_chat(body: dict[str, Any], authorization: str = Header()):
    state.groq_requests.append(body)
    queued = state.groq.pop(0) if state.groq else {}
    if isinstance(queued, int):
        return JSONResponse({"error": {"message": "stubbed failure", "type": "invalid_request_error"}}, queued)
    wanted = body["response_format"]["json_schema"]
    assert wanted["strict"] is True
    _assert_strict(wanted["schema"])
    fields, doc = wanted["schema"]["properties"], json.loads(body["messages"][1]["content"])
    make = _extract if "category" in fields else _analyse if "lead_temperature" in fields else _outcome
    return {"choices": [{"message": {"role": "assistant", "content": json.dumps(make(doc) | queued)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 150}}


# --- Sarvam ----------------------------------------------------------------------------

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Connection(Strict):
    connection_id: str
    agent_phone_number: str


class Overrides(Strict):
    initial_bot_message: str | None = None
    initial_state_name: str | None = None
    initial_language_name: str | None = None


class AppConfig(Strict):
    app_id: str
    app_version: int
    connection_config: Connection
    agent_variables: dict[str, Any] | None = None
    app_type: str = "agent"
    app_overrides: Overrides | None = None


class UserConfig(Strict):
    user_phone_number: str


class WebhookConfig(Strict):
    url: str
    metadata: dict[str, Any] | None = None


class Outbound(Strict):
    app_config: AppConfig
    user_config: UserConfig
    webhook_config: WebhookConfig | None = None


TALK = {
    "interested": ["Yes, I sent it. I would like to visit the property this weekend."],
    "human": ["Yes, but I want to talk to a real person please."],
    "opt_out": ["Please do not call me again."],
    "not_interested": ["I am not interested any more."],
}


def webhook_payload(attempt_id: str, scenario: str) -> dict[str, Any]:
    connected = scenario in TALK
    return {
        "attempt_id": attempt_id, "status": "connected" if connected else scenario,
        "channel_info": {"channel_type": "v2v", "channel_provider": "exotel", "agent_phone_number": "+918040000000"},
        "app_id": "agent", "app_version": 1, "duration": 42.5 if connected else None,
        "interaction_id": "20261224/abc123" if connected else None,
        "failure_reason": "exotel: Phone number is registered under TRAI NDNC" if scenario == "failed" else None,
        "final_agent_variables": {"disposition": "NA"} if connected else None,
        "webhook_config": {"url": "https://example.com", "metadata": None},
        "interaction_transcript": [{"role": "agent", "en_text": "Hello, I am an AI assistant. Is this a good time to talk?"},
                                   *({"role": "user", "en_text": t} for t in TALK[scenario]),
                                   {"role": "agent", "en_text": "Thank you. Our team will follow up."}] if connected else None}


@app.post("/sarvam/outbounds/v1/orgs/{org}/workspaces/{ws}/outbounds")
async def outbound(org: str, ws: str, body: Outbound, x_api_key: str = Header()):
    if state.sarvam_status != 200:
        return JSONResponse({"detail": "stubbed failure"}, state.sarvam_status)
    attempt = str(uuid.uuid4())
    state.calls.append({"attempt_id": attempt, **body.model_dump()})
    if state.auto_webhook:
        asyncio.get_running_loop().create_task(_deliver(body.webhook_config.url, attempt, state.auto_webhook))
    return {"attempt_id": attempt}


async def _deliver(url: str, attempt: str, scenario: str) -> None:
    await asyncio.sleep(2)
    async with httpx.AsyncClient() as client:
        for _ in range(2):  # delivered twice on purpose
            await client.post(url, json=webhook_payload(attempt, scenario))


@app.get("/sarvam/analytics/v1/{org}/{ws}/{agent}/attempts")
async def attempts(org: str, ws: str, agent: str, start_datetime: datetime, end_datetime: datetime, x_api_key: str = Header()):
    if x_api_key.startswith("bad"):
        return JSONResponse({"detail": "Invalid key"}, 401)
    items = list(state.attempts.values())
    return {"items": items, "total": len(items), "limit": 20, "offset": 0, "next_page_uri": "", "prev_page_uri": ""}


@app.get("/sarvam/analytics/v1/{org}/{ws}/{agent}/recordings/{interaction:path}")
async def recording(org: str, ws: str, agent: str, interaction: str, x_api_key: str = Header()):
    return Response(b"RIFF....WAVE", media_type="audio/wav")


@app.post("/control")
async def control(request: Request):
    for key, value in (await request.json()).items():
        setattr(state, key, value)
    return {"ok": True, "at": datetime.now(UTC).isoformat()}

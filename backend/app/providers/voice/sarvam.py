"""Sarvam Voice Agents adapter. Everything Sarvam-specific lives in this file.

Built from the published reference (read December 2026):
  place a call   https://docs.sarvam.ai/api-reference/instant-outbound/create
  webhook        https://docs.sarvam.ai/api-reference/instant-outbound/webhook-payload
  attempts       https://docs.sarvam.ai/api-reference/analytics/attempts
  transcripts    https://docs.sarvam.ai/api-reference/analytics/transcripts
  recordings     https://docs.sarvam.ai/api-reference/analytics/recordings

Two documented facts shape this adapter:
  * One webhook arrives, after the attempt ends. There are no ringing or answered events.
  * Instant-outbound webhooks are not signed by Sarvam, so each call gets its own
    callback URL carrying an HMAC of our call id.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ValidationError

from app.core import http
from app.core.security import sign, verify_signature
from app.providers.voice.base import (
    CallLogs,
    CallOutcomeUnknown,
    CallRejected,
    CallRequest,
    CallResult,
    FinalStatus,
    VoiceError,
    VoiceProvider,
)

STATUS: dict[str, FinalStatus] = {
    "connected": "completed", "no_answer": "no_answer", "busy": "busy", "failed": "failed",
}


@dataclass(slots=True)
class SarvamConfig:
    api_key: str = ""
    org_id: str = ""
    workspace_id: str = ""
    agent_id: str = ""
    agent_version: int | None = None
    connection_id: str = ""
    phone_number: str = ""
    webhook_secret: str = ""
    base_url: str = "https://apps.sarvam.ai/api"

    def missing(self) -> list[str]:
        return [f.name for f in fields(self) if getattr(self, f.name) in ("", None)]


class _Turn(BaseModel):
    role: str
    en_text: str


class _Webhook(BaseModel):
    attempt_id: str
    status: str
    duration: float | None = None
    interaction_id: str | None = None
    failure_reason: str | None = None
    final_agent_variables: dict[str, Any] | None = None
    interaction_transcript: list[_Turn] | None = None


class SarvamProvider(VoiceProvider):
    name = "sarvam"

    def __init__(self, config: SarvamConfig) -> None:
        if config.missing():
            raise ValueError("Sarvam is not fully configured")
        self.c = config
        base = config.base_url.rstrip("/")
        self._calls = f"{base}/outbounds/v1/orgs/{quote(config.org_id)}/workspaces/{quote(config.workspace_id)}/outbounds"
        self._analytics = (f"{base}/analytics/v1/{quote(config.org_id)}/{quote(config.workspace_id)}/"
                           f"{quote(config.agent_id)}")
        self._headers = {"X-API-Key": config.api_key}

    async def initiate_call(self, request: CallRequest) -> str:
        body = {
            "app_config": {
                "app_id": self.c.agent_id,
                "app_version": self.c.agent_version,
                "connection_config": {"connection_id": self.c.connection_id,
                                      "agent_phone_number": self.c.phone_number},
                # Variables must also be declared on the agent in Sarvam's dashboard.
                "agent_variables": {
                    "customer_name": request.customer_name,
                    "business_name": request.business_name,
                    "enquiry_summary": request.enquiry_summary,
                    "call_brief": request.brief,
                    "approved_information": request.approved_information,
                },
                "app_overrides": {"initial_bot_message": request.opening_line},
            },
            "user_config": {"user_phone_number": request.to_phone},
            "webhook_config": {"url": request.webhook_url, "metadata": {"call_id": request.call_id}},
        }
        try:
            async with http.client(timeout=httpx.Timeout(30, connect=8)) as client:
                res = await client.post(self._calls, headers=self._headers, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise CallRejected("Could not reach Sarvam.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise CallOutcomeUnknown(
                "The connection to Sarvam dropped before it confirmed the call.") from exc
        if res.status_code >= 500:
            raise CallOutcomeUnknown(f"Sarvam returned error {res.status_code} without confirming the call.")
        if not res.is_success:
            raise CallRejected(self._explain(res), retryable=res.status_code == 429)
        try:
            return str(res.json()["attempt_id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise CallOutcomeUnknown("Sarvam accepted the request but returned no attempt id.") from exc

    async def get_call_status(self, call_id: str, since: datetime) -> CallResult | None:
        params = {
            "start_datetime": (since - timedelta(minutes=5)).astimezone(UTC).isoformat(),
            "end_datetime": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            "filter_conditions": json.dumps([{"field": "attempt_id", "operator": "equals", "value": call_id}]),
            "limit": 1000,
        }
        res = await self._get("/attempts", params=params)
        if res.status_code in (400, 422):
            # The filterable fields are not all documented; the date range alone is enough.
            params.pop("filter_conditions")
            res = await self._get("/attempts", params=params)
        self._require_ok(res)
        for item in res.json().get("items", []):
            status = STATUS.get(item.get("connectivity_status") or "")
            if item.get("attempt_id") != call_id or status is None:
                continue
            if status == "completed" and not item.get("end_datetime"):
                return None  # still talking
            reason = item.get("failure_reason")
            return CallResult(
                provider_call_id=call_id, status=status, interaction_id=item.get("interaction_id"),
                duration_seconds=item.get("duration_in_seconds") if status == "completed" else None,
                failure_reason=None if reason in (None, "NO_FAILURE_REASON") else str(reason)[:300])
        return None

    async def handle_webhook(self, payload: dict[str, Any]) -> CallResult:
        try:
            hook = _Webhook.model_validate(payload)
        except ValidationError as exc:
            raise ValueError("Payload does not match Sarvam's documented webhook") from exc
        if hook.status not in STATUS:
            raise ValueError(f"Unknown Sarvam call status: {hook.status[:40]}")
        return CallResult(
            provider_call_id=hook.attempt_id, status=STATUS[hook.status], duration_seconds=hook.duration,
            interaction_id=hook.interaction_id, failure_reason=hook.failure_reason,
            transcript=[{"role": "agent" if t.role == "agent" else "customer", "text": t.en_text}
                        for t in hook.interaction_transcript or []],
            variables=hook.final_agent_variables or {})

    async def get_call_logs(self, call_id: str) -> CallLogs:
        res = await self._get(f"/transcripts/{quote(call_id)}")
        self._require_ok(res)
        return CallLogs([{"role": "agent" if m["role"] == "assistant" else "customer", "text": m["content"]}
                         for m in res.json().get("messages", [])])

    async def stream_recording(self, interaction_id: str) -> AsyncIterator[bytes]:
        async with (http.client(timeout=60) as client,
                    client.stream("GET", f"{self._analytics}/recordings/{quote(interaction_id)}",
                                  headers=self._headers) as res):
            if res.status_code == 404:
                raise VoiceError("Sarvam has no recording for this call.")
            if not res.is_success:
                raise VoiceError(f"Sarvam returned error {res.status_code} for the recording.")
            async for chunk in res.aiter_bytes():
                yield chunk

    def webhook_url(self, base_url: str, call_id: str) -> str:
        return f"{base_url}/api/webhooks/voice/sarvam/{call_id}/{sign(call_id, self.c.webhook_secret)}"

    def verify_webhook(self, call_id: str, signature: str) -> bool:
        return verify_signature(call_id, signature, self.c.webhook_secret)

    async def check(self) -> None:
        now = datetime.now(UTC)
        self._require_ok(await self._get("/attempts", params={
            "start_datetime": (now - timedelta(hours=1)).isoformat(), "end_datetime": now.isoformat(), "limit": 1}))

    async def _get(self, path: str, **kwargs: Any) -> httpx.Response:
        try:
            async with http.client() as client:
                return await client.get(self._analytics + path, headers=self._headers, **kwargs)
        except httpx.HTTPError as exc:
            raise VoiceError(f"Could not reach Sarvam ({type(exc).__name__}).") from exc

    def _require_ok(self, res: httpx.Response) -> None:
        if not res.is_success:
            raise VoiceError(self._explain(res))

    @staticmethod
    def _explain(res: httpx.Response) -> str:
        if res.status_code == 401:
            return "Sarvam rejected the API key for this organisation."
        if res.status_code == 403:
            return "The Sarvam API key is not authorised for this workspace."
        if res.status_code == 429:
            return "Sarvam rate limit reached."
        detail: Any = ""
        try:
            detail = res.json().get("detail", "")
            if isinstance(detail, list):
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])))}: {d.get('msg')}" for d in detail)
        except (ValueError, AttributeError):
            pass
        return f"Sarvam error {res.status_code}{': ' + str(detail)[:200] if detail else ''}"

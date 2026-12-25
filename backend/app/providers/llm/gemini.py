"""Gemini adapter: models.generateContent with a JSON schema.

https://ai.google.dev/gemini-api/docs/generate-content/structured-output
"""
from __future__ import annotations

import httpx
from pydantic import BaseModel

from app.core import http
from app.providers.llm.base import Answer, HttpLLM, LLMError, retry_after


class GeminiProvider(HttpLLM):
    name = "gemini"
    label = "Gemini"

    @property
    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._key}

    async def check(self) -> None:
        try:
            async with http.client(timeout=10) as client:
                res = await client.get(f"{self._base}/models/{self.model}", headers=self._headers)
        except httpx.HTTPError as exc:
            raise LLMError("Could not reach the Gemini API.", retryable=True) from exc
        self._raise_for_status(res)

    async def _ask(self, system: str, content: str, schema: type[BaseModel]) -> Answer:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": content}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema.model_json_schema(),
                "maxOutputTokens": 8192,
                "thinkingConfig": {"thinkingLevel": "LOW"},
            },
        }
        try:
            async with http.client(timeout=httpx.Timeout(self.timeout, connect=8)) as client:
                res = await client.post(f"{self._base}/models/{self.model}:generateContent", headers=self._headers, json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the Gemini API ({type(exc).__name__}).", retryable=True) from exc
        self._raise_for_status(res)
        payload = res.json()
        candidates = payload.get("candidates") or []
        if not candidates:
            reason = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise LLMError(f"Gemini returned no answer ({reason}).")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        usage = payload.get("usageMetadata", {})
        return Answer("".join(p.get("text", "") for p in parts if not p.get("thought")), usage.get("promptTokenCount", 0),
                      usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
                      candidates[0].get("finishReason", "unknown"))

    @staticmethod
    def _raise_for_status(res: httpx.Response) -> None:
        if res.is_success:
            return
        try:
            detail = str(res.json()["error"]["message"])[:200]
        except Exception:
            detail = "no details"
        code = res.status_code
        if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
            raise LLMError("Gemini rejected the API key.", auth=True)
        if code == 404:
            raise LLMError("The configured Gemini model was not found.")
        if code == 429:
            raise LLMError("Gemini rate limit or quota reached.", retryable=True, wait=retry_after(res))
        raise LLMError(f"Gemini error {code}: {detail}", retryable=code >= 500)

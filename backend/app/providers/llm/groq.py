"""Groq adapter: OpenAI-compatible chat completions with strict structured output.

https://console.groq.com/docs/structured-outputs
"""
from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel

from app.core import http
from app.providers.llm.base import Answer, HttpLLM, LLMError, retry_after


def strict_schema(node: Any) -> Any:
    """Strict mode wants every property required and no extras, and does not document support for limits.

    Limits move into the description, where the model still reads them. Pydantic enforces them afterwards.
    """
    if isinstance(node, list):
        return [strict_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    hints = [text.format(node[key]) for key, text in (
        ("maxLength", "At most {} characters."), ("maxItems", "At most {} items."),
        ("minimum", "Not below {}."), ("maximum", "Not above {}.")) if key in node]
    out = {k: ({name: strict_schema(p) for name, p in v.items()} if k in ("properties", "$defs") else strict_schema(v))
           for k, v in node.items() if k not in ("maxLength", "maxItems", "minimum", "maximum", "default", "title")}
    if hints:
        out["description"] = " ".join([*([node["description"].rstrip(".") + "."] if node.get("description") else []), *hints])
    if node.get("type") == "object":
        out["required"], out["additionalProperties"] = list(node.get("properties", {})), False
    return out


class GroqProvider(HttpLLM):
    name = "groq"
    label = "Groq"

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}"}

    async def check(self) -> None:
        try:
            async with http.client(timeout=10) as client:
                res = await client.get(f"{self._base}/models/{self.model}", headers=self._headers)
        except httpx.HTTPError as exc:
            raise LLMError("Could not reach the Groq API.", retryable=True) from exc
        self._raise_for_status(res)

    async def _ask(self, system: str, content: str, schema: type[BaseModel]) -> Answer:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "max_completion_tokens": 8192,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": schema.__name__.lower(), "strict": True, "schema": strict_schema(schema.model_json_schema())}},
        }
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        try:
            async with http.client(timeout=httpx.Timeout(self.timeout, connect=8)) as client:
                res = await client.post(f"{self._base}/chat/completions", headers=self._headers, json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the Groq API ({type(exc).__name__}).", retryable=True) from exc
        self._raise_for_status(res)
        payload = res.json()
        choices = payload.get("choices") or []
        if not choices:
            raise LLMError("Groq returned no answer.", retryable=True)
        usage = payload.get("usage") or {}
        return Answer(choices[0].get("message", {}).get("content") or "", usage.get("prompt_tokens", 0),
                      usage.get("completion_tokens", 0), choices[0].get("finish_reason") or "unknown")

    @staticmethod
    def _raise_for_status(res: httpx.Response) -> None:
        if res.is_success:
            return
        try:
            detail = str(res.json()["error"]["message"])[:200]
        except Exception:
            detail = "no details"
        code = res.status_code
        if code in (401, 403):
            raise LLMError("Groq rejected the API key.", auth=True)
        if code == 404:
            raise LLMError("The configured Groq model was not found.")
        if code in (429, 498):
            raise LLMError("Groq rate limit or quota reached.", retryable=True, wait=retry_after(res))
        # 400 with this wording is the model missing the schema, not a bad request.
        raise LLMError(f"Groq error {code}: {detail}", retryable=code >= 500 or "schema" in detail.lower())

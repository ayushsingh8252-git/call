"""Gemini and Groq: strict schemas, fallback in both directions, and the home page's try-it box."""
import asyncio

import pytest
from pydantic import BaseModel

from app.api.routes import playground
from app.core.config import get_settings
from app.providers.llm import base
from app.providers.llm.groq import strict_schema
from app.schemas.ai import Analysis, CallOutcome, Extraction
from app.services.orchestration.engine import resume_configured
from devtools import stub_providers as stub


@pytest.fixture
def keys(monkeypatch):
    def set_keys(gemini="", groq="", first="gemini"):
        s = get_settings()
        monkeypatch.setattr(s, "gemini_api_key", gemini)
        monkeypatch.setattr(s, "groq_api_key", groq)
        monkeypatch.setattr(s, "llm_provider", first)
    return set_keys


@pytest.mark.parametrize("schema", [Extraction, Analysis, CallOutcome])
def test_schemas_fit_strict_mode(schema):
    out = strict_schema(schema.model_json_schema())
    stub._assert_strict(out)
    assert set(out["properties"]) == set(schema.model_fields)
    assert not any(word in str(out) for word in ("'maxLength'", "'maxItems'", "'minimum'", "'default'"))


def test_limits_survive_as_instructions():
    out = strict_schema(Analysis.model_json_schema())["properties"]
    assert "At most 8 items." in out["missing_information"]["description"]
    assert "Not above 1." in out["confidence"]["description"]


async def test_groq_works_alone(client, work):
    await client.groq()
    r = await client.submit()
    await work()
    lead = await client.get(f"/leads/{r['lead_id']}")
    assert lead["temperature"] == "HOT" and lead["analysis"]["model"] == "openai/gpt-oss-120b"
    assert len(stub.state.groq_requests) == 2 and stub.state.gemini_requests == []


@pytest.mark.parametrize("failure", [429, 403, 500])
async def test_groq_takes_over_when_gemini_fails(client, work, failure):
    await client.gemini()
    await client.groq()
    stub.state.gemini = [failure]
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["by"]["classify"] == "completed"
    assert len(stub.state.groq_requests) == 1 and len(stub.state.gemini_requests) == 2


async def test_a_busy_provider_is_asked_again_but_one_without_quota_is_not(monkeypatch):
    asked = []

    class Fake(base.HttpLLM):
        def __init__(self, name, replies):
            super().__init__("key", "model", "http://x", 0, 0, backoff=0)
            self.name = self.label = name
            self.replies = replies

        async def _ask(self, system, content, schema):
            asked.append(self.name)
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return base.Answer(reply, 1, 1, "stop")

        async def check(self): ...

    class Reply(BaseModel):
        ok: bool

    monkeypatch.setattr(base, "MAX_ATTEMPTS", 3)
    busy = base.LLMError("busy", retryable=True)
    out_of_quota = base.LLMError("quota", retryable=True, wait=800)
    both = base.FallbackLLM([Fake("first", [busy, busy, '{"ok": true}']), Fake("second", [out_of_quota])])
    result = await both.generate(system="", content="", schema=Reply)
    assert result.value.ok and result.provider == "first" and result.attempts == 4
    assert asked == ["first", "second", "first", "first"]


async def test_order_follows_llm_provider(client, work, keys):
    keys("gemini-key", "groq-key", first="groq")
    assert [x["kind"] for x in (await client.get("/integrations"))["ai"]] == ["groq", "gemini"]
    await client.submit()
    await work()
    assert len(stub.state.groq_requests) == 2 and stub.state.gemini_requests == []


async def test_waits_only_when_every_key_is_rejected(client, work, keys):
    keys("gemini-key", "groq-key")
    stub.state.gemini, stub.state.groq = [403], [401]
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "WAITING_FOR_CONFIGURATION" and "rejected" in run["wait_reason"]


async def test_environment_key_wakes_waiting_work_after_a_restart(client, work, keys):
    r = await client.submit()
    await work()
    await resume_configured()
    assert (await client.run(r["run_id"]))["state"] == "WAITING_FOR_CONFIGURATION"
    keys(groq="groq-key")
    await resume_configured()
    await work()
    assert (await client.run(r["run_id"]))["by"]["classify"] == "completed"


async def test_a_bad_groq_key_is_refused(client):
    bad = await client.call("PUT", "/integrations/ai/groq", 422, json={"api_key": "bad-key-000"})
    assert "Groq rejected" in bad["detail"]


async def test_playground_reads_a_message_and_saves_nothing(client, keys):
    text = {"message": "I am looking for a 2BHK in Vadodara. My budget is around ₹45 lakh."}
    await client.call("POST", "/playground", 409, json=text)
    keys("gemini-key")
    out = await client.call("POST", "/playground", json=text)
    assert out["analysis"]["temperature"] == "HOT" and out["details"]["location"] == "Vadodara"
    spam = await client.call("POST", "/playground", json={"message": "50% off our webinar, unsubscribe here"})
    assert spam["analysis"] is None and spam["category"] == "spam"
    assert (await client.get("/leads"))["total"] == 0
    for _ in range(4):
        await client.http.post("/api/playground", json=text)
    assert (await client.http.post("/api/playground", json=text)).status_code == 429


async def test_playground_says_why_when_the_ai_is_too_slow(client, keys, monkeypatch):
    async def slow(*_):
        await asyncio.sleep(5)

    keys("gemini-key")
    monkeypatch.setattr(playground, "TIME_LIMIT", 0.05)
    monkeypatch.setattr(playground.ai, "extract", slow)
    out = await client.http.post("/api/playground", json={"message": "I am looking for a 2BHK in Vadodara."})
    assert out.status_code == 503 and "did not answer in time" in out.json()["detail"]

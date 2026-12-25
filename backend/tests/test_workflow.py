"""Website enquiry through the state machine, up to and including the voice stage."""
import asyncio
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select, update

from app.database.models import AgentEvent, AgentRun, Enquiry, Job, Lead, VoiceCall
from app.providers.voice.sarvam import SarvamProvider
from app.schemas.settings import WorkspaceSettings
from app.services import jobs
from app.services.voice import eligibility
from devtools import stub_providers as stub

REAL_NEXT_CALL_TIME = eligibility.next_call_time


async def test_submission_is_saved_before_any_ai(client, tx):
    r = await client.submit()
    assert r["lead"] == "LEAD-1001" and r["new_lead"]
    async with tx() as db:
        lead = await db.scalar(select(Lead))
        assert (lead.phone, lead.email) == ("+919876543210", "rahul@example.com")
        assert await db.scalar(select(func.count()).select_from(AgentEvent)) == 2
    run = await client.run(r["run_id"])
    assert run["state"] == "RECEIVED" and run["by"]["intake"] == "pending"


async def test_waits_for_gemini_then_resumes_and_waits_for_sarvam(client, work):
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "WAITING_FOR_CONFIGURATION" and run["by"]["extract"] == "waiting_config"
    assert (await client.gemini())["resumed"] == 1
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "WAITING_FOR_CONFIGURATION"
    assert run["wait_reason"] == "Waiting for Sarvam configuration"
    assert run["by"]["eligibility"] == "completed" and run["by"]["call"] == "waiting_config"
    assert run["by"]["result"] == run["by"]["handover"] == "pending"
    assert (await client.get("/calls"))["items"] == []
    lead = await client.get(f"/leads/{r['lead_id']}")
    assert lead["temperature"] == "HOT" and lead["location"] == "Vadodara" and "45 lakh" in lead["budget"]
    assert lead["analysis"]["model"] == "gemini-helium"
    ids = [e["id"] for e in run["events"]]
    assert ids == sorted(ids)
    order = ["enquiry.received", "lead.created", "intake.completed", "extract.completed", "analyse.completed",
             "lead.classified", "brief.completed", "voice.unavailable"]
    assert [t for t in run["types"] if t in order] == order


async def test_full_call_to_handover(client, work):
    await client.gemini()
    await client.sarvam()
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "CALL_IN_PROGRESS" and run["by"]["call"] == "running"
    sent = stub.state.calls[0]
    assert sent["user_config"]["user_phone_number"] == "+919876543210"
    assert "AI assistant" in sent["app_config"]["app_overrides"]["initial_bot_message"]
    assert (await client.hook("interested")).json() == {"received": True, "duplicate": False}
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "HUMAN_HANDOVER" and set(run["by"].values()) == {"completed"}
    call = (await client.get("/calls"))["items"][0]
    detail = await client.get(f"/calls/{call['id']}")
    assert detail["status"] == "completed" and detail["duration_seconds"] == 42.5 and detail["outcome"] == "interested"
    assert detail["transcript"][1]["role"] == "customer" and detail["phone"] == "+91 ••••• ••210"
    assert [e["type"] for e in detail["events"]] == ["created", "accepted", "result"]
    handover = (await client.get("/handovers"))["items"][0]
    assert handover["reason_code"] == "strong_interest" and handover["context"]["transcript"]
    await client.call("PATCH", f"/handovers/{handover['id']}", json={"action": "accept"})
    assert (await client.get(f"/leads/{r['lead_id']}"))["owner_id"] == client.me["id"]
    # A slip is undone without losing who had it.
    await client.call("PATCH", f"/handovers/{handover['id']}", 409, json={"action": "reopen"})
    await client.call("PATCH", f"/handovers/{handover['id']}", json={"action": "resolve"})
    assert (await client.get("/handovers"))["items"] == []
    back = await client.call("PATCH", f"/handovers/{handover['id']}", json={"action": "reopen"})
    assert (back["status"], back["assigned_to"]) == ("accepted", client.me["id"])
    # A deleted lead takes its work with it.
    await client.call("DELETE", f"/leads/{r['lead_id']}", 204)
    assert (await client.get("/handovers"))["items"] == [] and (await client.get("/status"))["needs_person"] == 0


async def test_webhook_security_and_replay(client, work, tx):
    await client.gemini()
    await client.sarvam()
    await client.submit()
    await work()
    call = stub.state.calls[0]
    path = httpx.URL(call["webhook_config"]["url"]).path
    payload = stub.webhook_payload(call["attempt_id"], "interested")
    assert (await client.http.post(path[:-4] + "0000", json=payload)).status_code == 401
    assert (await client.http.post(path, json=payload | {"attempt_id": "someone-else"})).status_code == 422
    assert (await client.http.post(path, json=payload | {"status": "ringing"})).status_code == 422
    assert (await client.http.post(path, content=b"not json")).status_code == 400
    assert (await client.http.post(path, json=payload)).json()["duplicate"] is False
    for scenario in ("interested", "failed"):
        assert (await client.hook(scenario)).json()["duplicate"] is True
    await work()
    assert len(stub.state.calls) == 1
    async with tx() as db:
        assert await db.scalar(select(func.count()).select_from(VoiceCall)) == 1


async def test_customer_asks_for_human_or_opts_out(client, work):
    await client.gemini()
    await client.sarvam()
    await client.submit()
    await work()
    await client.hook("human")
    await work()
    assert (await client.get("/handovers"))["items"][0]["reason_code"] == "wants_human"
    r = await client.submit(email="p@example.com", phone="98765 43211", name="Priya Patel")
    await work()
    await client.hook("opt_out")
    await work()
    assert (await client.run(r["run_id"]))["state"] == "CLOSED"
    assert (await client.get(f"/leads/{r['lead_id']}"))["opted_out"] is True
    await client.call("POST", f"/leads/{r['lead_id']}/call", 409)


async def test_no_answer_retries_once_then_hands_over(client, work, tx):
    await client.gemini()
    await client.sarvam()
    r = await client.submit()
    await work()
    await client.hook("no_answer")
    await work()
    run = await client.run(r["run_id"])
    assert run["by"]["call"] == "waiting" and len(stub.state.calls) == 1
    async with tx() as db:
        row = await db.scalar(select(AgentRun))
        row.data = {k: v for k, v in row.data.items() if k != "not_before"}
        await db.execute(update(Job).where(Job.kind == "run.advance", Job.status == "queued").values(run_at=datetime.now(UTC)))
    await work()
    assert len(stub.state.calls) == 2
    await client.hook("busy")
    await work()
    assert (await client.run(r["run_id"]))["state"] == "HUMAN_HANDOVER"
    assert (await client.get("/handovers"))["items"][0]["reason_code"] == "call_failed"


async def test_provider_failure_reaches_a_person_and_dnd_is_remembered(client, work):
    await client.gemini()
    await client.sarvam()
    stub.state.sarvam_status = 403
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["by"]["call"] == "failed" and run["state"] == "HUMAN_HANDOVER"
    call = (await client.get("/calls"))["items"][0]
    assert call["status"] == "failed" and "not authorised" in call["error"]
    stub.state.sarvam_status = 200
    r = await client.submit(email="n@example.com", phone="98765 43212")
    await work()
    await client.hook("failed")
    await work()
    assert (await client.get(f"/leads/{r['lead_id']}"))["opted_out"] is True


@pytest.mark.parametrize("failure", ["timeout", "crash", "server_error"])
async def test_never_redials_when_outcome_is_unknown(client, work, tx, monkeypatch, failure):
    await client.gemini()
    await client.sarvam()
    if failure == "server_error":
        stub.state.sarvam_status = 502
    else:
        async def broken(self, request):
            stub.state.calls.append({})
            if failure == "crash":
                raise asyncio.CancelledError  # the worker is killed mid-request
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: (_ for _ in ()).throw(httpx.ReadTimeout("t")))) as c:
                try:
                    await c.post("http://x")
                except httpx.HTTPError as exc:
                    from app.providers.voice.base import CallOutcomeUnknown
                    raise CallOutcomeUnknown("The connection to Sarvam dropped before it confirmed the call.") from exc
        monkeypatch.setattr(SarvamProvider, "initiate_call", broken)
    r = await client.submit()
    try:
        await work()
    except asyncio.CancelledError:
        async with tx() as db:  # what the queue does once the dead worker's lock expires
            await db.execute(update(Job).where(Job.status == "running").values(locked_at=datetime.now(UTC) - timedelta(minutes=6)))
        await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "HUMAN_HANDOVER" and len(stub.state.calls) <= 1
    assert (await client.get("/calls"))["items"][0]["status"] == "unknown"


async def test_lost_webhook_is_recovered_by_status_check(client, work, tx):
    await client.gemini()
    await client.sarvam()
    r = await client.submit()
    await work()
    attempt = stub.state.calls[0]["attempt_id"]
    stub.state.attempts["a"] = {"attempt_id": attempt, "connectivity_status": "no_answer", "failure_reason": "NO_FAILURE_REASON"}
    async with tx() as db:
        await db.execute(update(Job).where(Job.kind == "call.reconcile").values(run_at=datetime.now(UTC)))
    await work()
    assert (await client.get("/calls"))["items"][0]["status"] == "no_answer"
    assert (await client.run(r["run_id"]))["by"]["call"] == "waiting"


@pytest.mark.parametrize(("over", "code"), [({"consent_to_call": False}, "no_consent"), ({"phone": None, "consent_to_call": False}, "missing_phone")])
async def test_ineligible_leads_go_to_a_person(client, work, over, code):
    await client.gemini()
    await client.sarvam()
    r = await client.submit(**over)
    await work()
    assert (await client.run(r["run_id"]))["state"] == "HUMAN_REVIEW" and stub.state.calls == []
    assert (await client.get("/handovers"))["items"][0]["reason_code"] == code


async def test_old_enquiries_need_approval_when_voice_is_switched_on(client, work, tx):
    await client.gemini()
    r = await client.submit()
    await work()
    async with tx() as db:
        await db.execute(update(AgentRun).values(created_at=datetime.now(UTC) - timedelta(days=3)))
    await client.sarvam()
    await work()
    assert (await client.run(r["run_id"]))["state"] == "WAITING_FOR_APPROVAL" and stub.state.calls == []
    await client.call("POST", f"/runs/{r['run_id']}/approve")
    await work()
    assert len(stub.state.calls) == 1


async def test_demo_workspace_never_dials(client, work):
    await client.gemini(ws=client.demo)
    r = await client.submit(ws=client.demo)
    await work()
    assert (await client.run(r["run_id"], ws=client.demo))["wait_reason"] == "Waiting for Sarvam configuration"
    await client.sarvam(ws=client.demo)
    await work()
    assert (await client.run(r["run_id"], ws=client.demo))["state"] == "HUMAN_REVIEW" and stub.state.calls == []


async def test_pause_resume_cancel(client, work):
    await client.gemini()
    r = await client.submit()
    await client.call("POST", f"/runs/{r['run_id']}/pause")
    await work()
    assert (await client.run(r["run_id"]))["state"] == "RECEIVED"
    await client.call("POST", f"/runs/{r['run_id']}/resume")
    await work()
    assert (await client.run(r["run_id"]))["state"] == "WAITING_FOR_CONFIGURATION"
    await client.call("POST", f"/runs/{r['run_id']}/cancel")
    await client.call("POST", f"/runs/{r['run_id']}/cancel", 409)
    await client.sarvam()
    await work()
    assert stub.state.calls == []


async def test_ai_failures_are_shown_and_can_be_retried(client, work, tx):
    await client.gemini()
    stub.state.gemini = [500, 500, "not json", 500]
    r = await client.submit()
    for attempt in range(4):
        await work()
        run = await client.run(r["run_id"])
        assert run["by"]["extract"] == ("waiting" if attempt < 3 else "failed")
        async with tx() as db:
            await db.execute(update(Job).where(Job.status == "queued").values(run_at=datetime.now(UTC)))
    assert run["state"] == "FAILED" and "Gemini" in run["error"]
    assert (await client.get("/handovers"))["items"][0]["reason_code"] == "ai_failed"
    await client.call("POST", f"/runs/{r['run_id']}/retry")
    assert (await client.get("/handovers"))["items"] == []
    await client.sarvam()
    await work()
    await client.hook("human")
    await work()
    # The new handover describes the call, not the failure that was retried.
    assert [h["reason_code"] for h in (await client.get("/handovers"))["items"]] == ["wants_human"]
    assert (await client.run(r["run_id"]))["by"]["handover"] == "completed"


async def test_queue_survives_generic_query_plans(client, tx):
    """Postgres swaps in a generic plan after five executions on one connection."""
    async with tx() as db:
        for _ in range(12):
            await jobs.enqueue(db, "noop", {}, dedupe_key="same")
        assert await db.scalar(select(func.count()).select_from(Job).where(Job.kind == "noop")) == 1


async def test_long_model_answers_are_shortened_not_rejected(client, work):
    await client.gemini()
    stub.state.gemini = [{}, {"summary": "x" * 5000, "missing_information": ["y" * 500]}]
    r = await client.submit()
    await work()
    lead = await client.get(f"/leads/{r['lead_id']}")
    assert len(lead["summary"]) == 600 and len(lead["analysis"]["missing_information"][0]) == 80


async def test_rejected_key_waits_for_configuration(client, work):
    await client.call("PUT", "/integrations/ai/gemini", 422, json={"api_key": "bad-key-000"})
    await client.gemini()
    stub.state.gemini = [403]
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["state"] == "WAITING_FOR_CONFIGURATION" and "rejected" in run["wait_reason"]


@pytest.mark.parametrize(("ai", "temperature", "state"), [
    ({"confidence": 0.4}, "NEEDS_REVIEW", "HUMAN_REVIEW"), ({"lead_temperature": "COLD"}, "COLD", "FOLLOW_UP_REQUIRED")])
async def test_policy_overrides_the_model(client, work, ai, temperature, state):
    await client.gemini()
    await client.sarvam()
    stub.state.gemini = [{}, ai]
    r = await client.submit()
    await work()
    assert (await client.run(r["run_id"]))["state"] == state and stub.state.calls == []
    assert (await client.get(f"/leads/{r['lead_id']}"))["temperature"] == temperature


async def test_duplicates_and_idempotency(client, work, tx):
    a = await client.submit(key="same-key-1")
    b = await client.submit(key="same-key-1")
    assert a["run_id"] == b["run_id"]
    # A stranger reusing the email cannot redirect calls to another number.
    c = await client.submit(phone="98765 40000")
    assert c["lead_id"] == a["lead_id"] and not c["new_lead"]
    results = await asyncio.gather(*(client.submit(email="new@example.com", phone="98765 43299") for _ in range(5)))
    assert len({x["lead_id"] for x in results}) == 1
    async with tx() as db:
        assert await db.scalar(select(func.count()).select_from(Lead)) == 2
        assert await db.scalar(select(func.count()).select_from(Enquiry)) == 7
        assert (await db.scalar(select(Lead).order_by(Lead.number))).phone == "+919876543210"


async def test_repeat_enquiry_does_not_call_twice(client, work):
    await client.gemini()
    await client.sarvam()
    await client.submit()
    await client.submit()
    await work()
    assert len(stub.state.calls) == 1


async def test_validation_messages(client):
    bad = await client.submit(422, phone="12345")
    assert "valid phone" in bad["fields"]["phone"]
    assert "phone number or an email" in (await client.submit(422, phone="", email="", consent_to_call=False))["detail"]
    await client.submit(422, phone=None)  # consent without a number


def test_calling_hours():
    ws, ist = WorkspaceSettings(), ZoneInfo("Asia/Kolkata")
    assert REAL_NEXT_CALL_TIME(ws, datetime(2026, 12, 23, 12, tzinfo=ist)) is None
    assert REAL_NEXT_CALL_TIME(ws, datetime(2026, 12, 23, 22, tzinfo=ist)) == datetime(2026, 12, 24, 10, tzinfo=ist)
    # Saturday evening skips Sunday
    assert REAL_NEXT_CALL_TIME(ws, datetime(2026, 12, 26, 20, tzinfo=ist)) == datetime(2026, 12, 28, 10, tzinfo=ist)
    with pytest.raises(ValueError):
        WorkspaceSettings(call_end=time(22, 0))


async def test_outside_calling_hours_waits(client, work, monkeypatch):
    monkeypatch.setattr(eligibility, "next_call_time", lambda ws, now: now + timedelta(hours=8))
    await client.gemini()
    await client.sarvam()
    r = await client.submit()
    await work()
    run = await client.run(r["run_id"])
    assert run["by"]["eligibility"] == "waiting" and "Outside calling hours" in run["wait_reason"] and stub.state.calls == []

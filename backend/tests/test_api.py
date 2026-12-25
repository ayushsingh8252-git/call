"""Access control, public forms, live events, follow-ups and secrets."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import delete, select, update
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.core.logging import redact
from app.database.models import Enquiry, FormKey, Integration, Lead, User
from app.database.session import transaction
from app.events.publisher import publish
from app.main import app


async def test_opens_without_sign_in(client):
    """The first visit creates one owner, even when a page sends several requests at once."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test") as visitor:
        first = await visitor.get("/api/me")
        assert first.status_code == 200 and first.json()["id"] == client.me["id"]  # an existing owner is kept
        async with transaction() as db:
            await db.execute(delete(User))
        seen = await asyncio.gather(*(visitor.get("/api/me") for _ in range(6)))
        assert len({r.json()["id"] for r in seen}) == 1
        assert [w["is_demo"] for w in seen[0].json()["workspaces"]] == [False, True]
        assert (await visitor.post("/api/auth/login", json={})).status_code == 404


async def test_other_websites_cannot_write(client):
    body = {"full_name": "Mallory"}
    assert (await client.http.patch("/api/me", json=body, headers={"X-Requested-With": ""})).status_code == 403
    assert (await client.http.patch("/api/me", json=body, headers={"Origin": "https://evil.example"})).status_code == 403
    assert (await client.http.patch("/api/me", json=body)).status_code == 200


async def test_workspaces_are_isolated(client, other):
    r = await client.submit()
    await client.call("POST", f"/leads/{r['lead_id']}/follow-ups", 201,
                      json={"title": "Call back", "due_at": datetime.now(UTC).isoformat()})
    await other.get(f"/leads/{r['lead_id']}", expect=404)
    await other.get(f"/runs/{r['run_id']}", expect=404)
    await other.call("POST", f"/runs/{r['run_id']}/cancel", 404)
    await other.get("/leads", ws=client.ws, expect=404)
    for path in ("/leads", "/events", "/follow-ups", "/runs"):
        assert (await other.get(path))["items"] == []


async def test_team_members_can_be_assigned(client):
    person = {"email": "vikram@example.com", "full_name": "Vikram"}
    added = await client.call("POST", "/workspace/members", 201, json=person)
    await client.call("POST", "/workspace/members", 409, json=person)
    r = await client.submit()
    lead = await client.call("PATCH", f"/leads/{r['lead_id']}", json={"owner_id": added["id"]})
    assert lead["owner_id"] == added["id"]


async def test_public_form(client, tx):
    made = await client.call("POST", "/integrations/website/keys", 201,
                             json={"name": "Main site", "allowed_origins": ["https://shop.example/contact"]})
    async with tx() as db:
        assert made["key"] not in (await db.scalar(select(FormKey))).key_hash
    body = {"name": "Priya Patel", "phone": "9876543211", "message": "Tell me about villas", "consent_to_call": True}

    async def post(key=made["key"], origin="https://shop.example", **over):
        return await client.http.post("/api/public/enquiries", json=body | over, headers={
            "X-Form-Key": key, "Idempotency-Key": uuid.uuid4().hex, "Origin": origin, "X-Requested-With": ""})
    ok = await post()
    assert ok.status_code == 202 and ok.json() == {"received": True}
    assert ok.headers["access-control-allow-origin"] == "https://shop.example"
    assert (await post(origin="https://evil.example")).status_code == 403
    assert (await post(key="pk_live_wrong")).status_code == 401
    assert (await post(website="http://spam", phone="9876543219")).status_code == 202
    assert (await client.get("/leads"))["total"] == 1
    preflight = await client.http.options("/api/public/enquiries", headers={"Origin": "https://shop.example"})
    assert "X-Form-Key" in preflight.headers["access-control-allow-headers"]
    assert preflight.headers["access-control-allow-origin"] == "https://shop.example"
    # The visitor's browser can only show why a form was refused if errors carry the header too.
    refused = await post(phone="12")
    assert refused.status_code == 422 and "phone" in refused.json()["fields"]
    assert refused.headers["access-control-allow-origin"] == "https://shop.example"
    assert (await post(key="pk_live_wrong")).headers["access-control-allow-origin"] == "https://shop.example"
    assert "access-control-allow-origin" not in (await client.http.get("/api/leads", headers={"Origin": "https://shop.example"})).headers
    await client.call("DELETE", f"/integrations/website/keys/{made['id']}", 204)
    assert (await post()).status_code == 401


async def test_secrets_are_encrypted_and_never_returned(client, tx):
    await client.sarvam()
    assert "sk-sarvam-secret" not in str(await client.get("/integrations"))
    async with tx() as db:
        assert "sk-sarvam-secret" not in (await db.scalar(select(Integration))).secrets_encrypted


async def test_calling_cannot_be_enabled_untested(client):
    await client.call("PUT", "/integrations/sarvam", json={
        "api_key": "bad-key", "org_id": "o", "workspace_id": "w", "agent_id": "a", "agent_version": 1,
        "connection_id": "c", "phone_number": "+918040001234"})
    tested = await client.call("POST", "/integrations/sarvam/test")
    assert not tested["ok"] and "rejected" in tested["error"]
    await client.call("POST", "/integrations/sarvam/toggle", 409, json={"enabled": True})


async def test_follow_ups_assignment_and_metrics(client):
    r = await client.submit()
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    f = await client.call("POST", f"/leads/{r['lead_id']}/follow-ups", 201,
                          json={"title": "Send brochure", "due_at": due, "assignee_id": client.me["id"]})
    await client.call("POST", f"/leads/{r['lead_id']}/follow-ups", 422,
                      json={"title": "Send brochure", "due_at": due, "assignee_id": str(uuid.uuid4())})
    overview = await client.get("/overview")
    assert len(overview["series"]) == 7 and overview["series"][-1]["website"] == 1 and overview["median_seconds_to_qualify"] is None
    assert [s["count"] for s in overview["stages"]] == [1, 0, 0, 0, 0] and overview["enquiries_ever"] == 1
    await client.call("PATCH", f"/follow-ups/{f['id']}", json={"status": "done"})
    assert (await client.get("/follow-ups"))["items"] == []
    await client.call("PATCH", f"/leads/{r['lead_id']}", json={"status": "won", "owner_id": client.me["id"]})
    assert (await client.get("/leads?q=rahul"))["items"][0]["status"] == "won"


async def test_dashboard_figures_match_the_lists_they_open(client, tx):
    old = await client.submit()
    new = await client.submit(email="p@example.com", phone="98765 43211", name="Priya Patel")
    async with tx() as db:
        for model, column in ((Lead, Lead.id), (Enquiry, Enquiry.lead_id)):
            await db.execute(update(model).where(column == uuid.UUID(old["lead_id"])).values(created_at=datetime.now(UTC) - timedelta(days=8)))
        await db.execute(update(Lead).where(Lead.id == uuid.UUID(new["lead_id"])).values(temperature="WARM"))
    await client.call("PATCH", f"/leads/{new['lead_id']}", json={"status": "won"})
    week = await client.get("/overview?days=7")
    assert [(s["key"], s["count"], s["before"]) for s in week["stages"]] == [
        ("leads", 1, 1), ("qualified", 1, 0), ("called", 0, 0), ("answered", 0, 0), ("won", 1, 0)]
    for s in week["stages"]:
        assert (await client.get(f"/leads?days=7&filter={s['filter']}"))["total"] == s["count"]
    assert week["temperatures"] == {"WARM": 1}
    assert (await client.get("/overview?days=30"))["stages"][0]["count"] == 2
    today = await client.get("/overview?days=1")
    assert today["unit"] == "hour" and len(today["series"]) == 24 and sum(x["website"] for x in today["series"]) == 1
    busy = [x["at"][:10] for x in (await client.get("/overview?days=30"))["series"] if x["website"]]
    assert len(busy) == 2
    assert [x["name"] for x in (await client.get(f"/leads?day={busy[0]}"))["items"]] == ["Rahul Sharma"]
    await client.get("/overview?days=0", expect=422)


async def test_live_events_replay_in_order(client, other, tx):
    for n in range(3):
        async with tx() as db:
            await publish(db, uuid.UUID(client.ws), "test.event", f"event {n}")
    async with tx() as db:
        await publish(db, uuid.UUID(other.ws), "test.event", "someone else's")
    ticket = await client.get("/events/ticket")
    assert ticket["url"] == "ws://api.test/api/events/ws"
    first = ticket["last_id"] - 2

    def read(after, count):
        # No lifespan here: replay reads the table, so it works without the listener.
        with TestClient(app).websocket_connect(f"/api/events/ws?ticket={ticket['ticket']}&after={after}") as ws:
            assert ws.receive_json() == {"kind": "hello"}
            return [ws.receive_json()["event"]["message"] for _ in range(count)]
    from app.database.session import engine
    await engine.dispose()
    seen = await asyncio.to_thread(_isolated, read, first - 1, 3)
    assert seen == ["event 0", "event 1", "event 2"]
    assert await asyncio.to_thread(_isolated, read, first, 2) == ["event 1", "event 2"]

    def reject():
        with TestClient(app).websocket_connect("/api/events/ws?ticket=forged"):
            pass
    with pytest.raises(WebSocketDisconnect):
        await asyncio.to_thread(reject)


def _isolated(read, after, count):
    """TestClient runs its own event loop, so give it its own connection pool."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import get_settings
    from app.events import websocket_manager
    original = websocket_manager.SessionFactory
    websocket_manager.SessionFactory = async_sessionmaker(create_async_engine(get_settings().database_url, poolclass=NullPool))
    try:
        return read(after, count)
    finally:
        websocket_manager.SessionFactory = original


async def test_health(client):
    assert (await client.http.get("/healthz")).json() == {"ok": True}
    assert (await client.http.get("/readyz")).json()["database"] == "ok"


def test_logs_are_redacted():
    line = redact('api_key="abc123" call +919876543210 rahul@example.com x-api-key: zzz')
    for secret in ("abc123", "98765432", "rahul@", "zzz"):
        assert secret not in line


def test_bad_configuration_is_refused():
    good = {"database_url": "postgresql://x/y", "jwt_secret": "x" * 32, "encryption_key": "a2tra2tra2tra2tra2tra2tra2tra2tra2tra2tra2s="}
    assert Settings(_env_file=None, **good).sarvam_api_key == ""
    for bad in ({"jwt_secret": "short"}, {"encryption_key": "nope"}, {"app_env": "production"},
                {"app_env": "production", "frontend_url": "https://a.example", "backend_url": "https://a.example"}):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **good | bad)

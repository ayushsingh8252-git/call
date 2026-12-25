import asyncio
import base64
import os
import uuid

ADMIN = os.environ.get("TEST_DATABASE_URL", "postgresql://pickup:pickup@127.0.0.1:5461/pickup")
# Each pytest process gets its own database, so test files can run side by side.
DB_NAME = f"pickup_test_{os.getpid()}"
os.environ.update({
    "PICKUP_IGNORE_ENV_FILE": "1",  # real keys in .env must never reach the tests
    "APP_ENV": "test", "DATABASE_URL": ADMIN.rsplit("/", 1)[0] + f"/{DB_NAME}", "JWT_SECRET": "t" * 40,
    "ENCRYPTION_KEY": base64.urlsafe_b64encode(b"k" * 32).decode(), "FRONTEND_URL": "http://app.test",
    "BACKEND_URL": "http://api.test", "GEMINI_API_KEY": "", "REDIS_URL": "", "LOG_LEVEL": "ERROR", "LLM_PROVIDER": "gemini",
    "GROQ_API_KEY": "", "GROQ_API_BASE_URL": "http://stub/groq", "GEMINI_API_BASE_URL": "http://stub/gemini", "SARVAM_API_BASE_URL": "http://stub/sarvam", "VOICE_ENABLED": "false",
    "SARVAM_API_KEY": "", "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "csecret", "GMAIL_PUBSUB_TOPIC": "",
    "GOOGLE_REDIRECT_URI": "",
})

import asyncpg  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import Request  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import http, ratelimit  # noqa: E402
from app.core.permissions import Db, check_csrf, current_user  # noqa: E402
from app.database.models import Base, User  # noqa: E402
from app.database.session import engine, transaction  # noqa: E402
from app.main import app  # noqa: E402
from app.providers.llm import base as llm  # noqa: E402
from app.services.accounts import create_account  # noqa: E402
from app.services.voice import eligibility  # noqa: E402
from app.workers.tasks import drain  # noqa: E402
from devtools import stub_providers as stub  # noqa: E402


async def person_or_owner(request: Request, db: Db) -> User:
    """The app only ever has one owner. Tests need two people to prove that workspaces stay apart."""
    if person := request.headers.get("x-test-user"):
        check_csrf(request)
        return await db.get_one(User, uuid.UUID(person))
    return await current_user(request, db)


app.dependency_overrides[current_user] = person_or_owner


def _admin(sql: str) -> None:
    async def go():
        conn = await asyncpg.connect(ADMIN)
        await conn.execute(sql)
        await conn.close()
    asyncio.run(go())


def pytest_sessionstart(session):
    _admin(f'create database "{DB_NAME}"')
    command.upgrade(Config("alembic.ini"), "head")


def pytest_sessionfinish(session, exitstatus):
    _admin(f'drop database if exists "{DB_NAME}" with (force)')


@pytest.fixture(autouse=True)
async def clean(monkeypatch):
    async with engine.begin() as conn:
        await conn.execute(text("truncate " + ", ".join(t.name for t in Base.metadata.sorted_tables) + " cascade"))
    stub.reset()
    ratelimit.reset()
    monkeypatch.setattr(http, "transport", httpx.ASGITransport(app=stub.app))
    monkeypatch.setattr(llm, "MAX_ATTEMPTS", 1)
    # Tests run at any hour. The real rule has its own test.
    monkeypatch.setattr(eligibility, "next_call_time", lambda ws, now: None)
    yield


class Client:
    """A browser with the app open: CSRF header and workspace header."""

    def __init__(self) -> None:
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api.test",
                                      headers={"X-Requested-With": "pickup"})
        self.ws = self.demo = ""

    async def as_person(self, email: str) -> "Client":
        async with transaction() as db:
            self.http.headers["X-Test-User"] = str((await create_account(db, email, "Asha Mehta", "Mehta Homes")).id)
        self.me = (await self.http.get("/api/me")).json()
        self.ws = next(w["id"] for w in self.me["workspaces"] if not w["is_demo"])
        self.demo = next(w["id"] for w in self.me["workspaces"] if w["is_demo"])
        return self

    async def call(self, method: str, path: str, expect: int = 200, ws: str | None = None, **kw):
        headers = {"X-Workspace-Id": ws or self.ws, **kw.pop("headers", {})}
        res = await self.http.request(method, f"/api{path}", headers=headers, **kw)
        assert res.status_code == expect, f"{res.status_code} {res.text}"
        return res.json() if res.content else None

    async def get(self, path, **kw):
        return await self.call("GET", path, **kw)

    async def submit(self, expect=201, ws=None, key=None, **over):
        body = {"name": "Rahul Sharma", "email": "rahul@example.com", "phone": "98765 43210", "consent_to_call": True,
                "message": "I am looking for a 2BHK apartment in Vadodara. My budget is around ₹45 lakh."} | over
        return await self.call("POST", "/enquiries", expect, ws, json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex})

    async def gemini(self, ws=None):
        return await self.call("PUT", "/integrations/ai/gemini", ws=ws, json={"api_key": "test-key-123"})

    async def groq(self, ws=None):
        return await self.call("PUT", "/integrations/ai/groq", ws=ws, json={"api_key": "gsk-test-123"})

    async def sarvam(self, ws=None):
        await self.call("PUT", "/integrations/sarvam", ws=ws, json={
            "api_key": "sk-sarvam-secret", "org_id": "org", "workspace_id": "wsp", "agent_id": "agent", "agent_version": 1,
            "connection_id": "conn", "phone_number": "+918040001234"})
        assert (await self.call("POST", "/integrations/sarvam/test", ws=ws))["ok"]
        return await self.call("POST", "/integrations/sarvam/toggle", ws=ws, json={"enabled": True})

    async def run(self, run_id, ws=None):
        run = await self.get(f"/runs/{run_id}", ws=ws)
        run["by"] = {s["key"]: s["status"] for s in run["steps"]}
        run["types"] = [e["type"] for e in run["events"]]
        return run

    async def hook(self, scenario: str, index: int = -1, **over):
        call = stub.state.calls[index]
        url = httpx.URL(call["webhook_config"]["url"])
        return await self.http.post(url.path, json=stub.webhook_payload(call["attempt_id"], scenario) | over)


@pytest.fixture
async def client():
    c = await Client().as_person("asha@example.com")
    yield c
    await c.http.aclose()


@pytest.fixture
async def other():
    c = await Client().as_person("other@example.com")
    yield c
    await c.http.aclose()


@pytest.fixture
def work():
    return drain


@pytest.fixture
def tx():
    return transaction

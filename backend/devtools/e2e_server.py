"""The real API and worker against stub vendors and a fresh database. For end-to-end tests only.

    python -m devtools.e2e_server        API on :8100, stubs on :8099, for a web app on :3100

Gemini, Groq and Sarvam are played by devtools/stub_providers.py, so nothing leaves this machine
and no phone rings.
"""
import asyncio
import base64
import os
import uuid

ADMIN = os.environ.get("TEST_DATABASE_URL", "postgresql://pickup:pickup@127.0.0.1:5461/pickup")
DB = "pickup_e2e"
os.environ.update({
    "PICKUP_IGNORE_ENV_FILE": "1",  # real keys in .env must never reach the tests
    "APP_ENV": "development", "DATABASE_URL": f"{ADMIN.rsplit('/', 1)[0]}/{DB}",
    "FRONTEND_URL": "http://localhost:3100", "BACKEND_URL": "http://127.0.0.1:8100",
    "JWT_SECRET": "e2e-only-" * 5, "ENCRYPTION_KEY": base64.urlsafe_b64encode(b"e" * 32).decode(),
    "LLM_PROVIDER": "gemini", "GROQ_API_KEY": "", "GROQ_API_BASE_URL": "http://127.0.0.1:8099/groq", "LOG_LEVEL": "WARNING", "REDIS_URL": "", "VOICE_ENABLED": "false",
    "GEMINI_API_KEY": "", "SARVAM_API_KEY": "", "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "",
    "GEMINI_API_BASE_URL": "http://127.0.0.1:8099/gemini", "SARVAM_API_BASE_URL": "http://localhost:8099/sarvam",
})

import asyncpg  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import Request, Response  # noqa: E402


async def recreate() -> None:
    conn = await asyncpg.connect(ADMIN)
    await conn.execute(f'drop database if exists "{DB}" with (force)')
    await conn.execute(f'create database "{DB}"')
    await conn.close()


def separate_people(app) -> None:
    """The app has one owner. Browser tests run side by side, so here a cookie gives each test its own."""
    from app.core.permissions import Db, check_csrf, current_user
    from app.database.models import User
    from app.services.accounts import create_account

    async def person(request: Request, db: Db) -> User:
        if known := request.cookies.get("e2e_person"):
            check_csrf(request)
            return await db.get_one(User, uuid.UUID(known))
        return await current_user(request, db)

    @app.post("/api/e2e/person")
    async def new_person(response: Response, db: Db):
        user = await create_account(db, f"{uuid.uuid4()}@example.com", "Asha Mehta", "Mehta Homes")
        await db.commit()
        response.set_cookie("e2e_person", str(user.id), httponly=True, samesite="lax", path="/")
        return {"ok": True}

    app.dependency_overrides[current_user] = person


async def serve() -> None:
    from app.main import app
    from app.workers.tasks import main as worker
    from devtools.stub_providers import app as stubs

    separate_people(app)
    await asyncio.gather(
        uvicorn.Server(uvicorn.Config(stubs, port=8099, log_level="warning")).serve(),
        uvicorn.Server(uvicorn.Config(app, port=8100, log_config=None, timeout_keep_alive=75)).serve(),
        worker())


if __name__ == "__main__":
    asyncio.run(recreate())
    command.upgrade(Config("alembic.ini"), "head")
    asyncio.run(serve())

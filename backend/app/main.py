from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import (
    agents,
    calls,
    emails,
    enquiries,
    events,
    followups,
    health,
    integrations,
    leads,
    overview,
    playground,
    webhooks,
    workspace,
)
from app.core.config import get_settings
from app.core.logging import request_id, setup_logging
from app.database.session import engine
from app.events.websocket_manager import manager

settings = get_settings()
setup_logging(settings.log_level)
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await manager.start()
    yield
    await manager.stop()
    await engine.dispose()


app = FastAPI(title="Pickup API", version="1.0.0", lifespan=lifespan,
              docs_url=None if settings.is_production else "/api/docs", redoc_url=None,
              openapi_url=None if settings.is_production else "/api/openapi.json")


@app.middleware("http")
async def context(request: Request, call_next):
    rid = uuid.uuid4().hex[:12]
    token, started = request_id.set(rid), time.monotonic()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error")
        response = JSONResponse({"detail": "Something went wrong on our side.", "request_id": rid}, 500)
    response.headers.update({"X-Request-Id": rid, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                             "X-Frame-Options": "DENY"})
    response.headers.setdefault("Cache-Control", "no-store")
    # Set here so that errors carry it too. Without it, a customer's website cannot read why a form was refused.
    if request.url.path == "/api/public/enquiries" and (origin := request.headers.get("origin")):
        response.headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin"})
    # Webhook paths carry a signature, so only the route's shape is logged.
    route = request.scope.get("route")
    log.info("request", extra={"method": request.method, "path": getattr(route, "path", "unmatched"),
                               "status": response.status_code, "duration_ms": int((time.monotonic() - started) * 1000)})
    request_id.reset(token)
    return response


# No CORS middleware on purpose: the app is served from the same origin, and the public form
# endpoint is the only one other websites may read (see context above).


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    """One readable sentence plus per-field messages. Submitted values are not echoed back."""
    fields = {}
    for e in exc.errors():
        name = ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "header")) or "form"
        fields.setdefault(name, e["msg"].removeprefix("Value error, "))
    return JSONResponse({"detail": next(iter(fields.values()), "Invalid request"), "fields": fields}, 422)


api = APIRouter(prefix="/api")
for module in (workspace, enquiries, emails, leads, agents, events, calls, followups, overview, integrations, webhooks, playground):
    api.include_router(module.router)
app.include_router(api)
app.include_router(health.router)

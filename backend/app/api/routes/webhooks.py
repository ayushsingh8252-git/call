"""Inbound provider callbacks. Each request is authenticated before its body is used."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import uuid

import jwt
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.core.config import get_settings
from app.core.permissions import Db
from app.core.ratelimit import client_ip, limit
from app.database.models import Integration, VoiceCall
from app.services import jobs
from app.services.provider_config import get_voice
from app.services.voice.results import apply_result

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
log = logging.getLogger(__name__)
_google_keys = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", cache_keys=True)
MAX_BODY = 1_000_000


async def _json(request: Request) -> dict:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Payload too large.")
    try:
        body = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "Body is not valid JSON.") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "Body must be a JSON object.")
    return body


@router.post("/voice/{provider}/{call_id}/{signature}")
async def voice_result(provider: str, call_id: uuid.UUID, signature: str, request: Request, db: Db):
    await limit(f"hook:{client_ip(request)}", 300)
    call = await db.get(VoiceCall, call_id)
    voice = await get_voice(db, call.workspace_id) if call and call.provider == provider else None
    if not voice or not voice.provider or not voice.provider.verify_webhook(str(call_id), signature):
        raise HTTPException(401, "Invalid signature.")
    try:
        result = await voice.provider.handle_webhook(await _json(request))
        applied = await apply_result(db, call_id, result, "webhook")
    except ValueError as exc:
        log.warning("voice webhook rejected: %s", exc)
        raise HTTPException(422, "Unexpected payload for this call.") from exc
    await db.commit()
    return {"received": True, "duplicate": not applied}


@router.post("/gmail")
async def gmail_push(request: Request, db: Db):
    """Pub/Sub push. It only says "something changed": the sync job reads Gmail itself."""
    s = get_settings()
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not s.gmail_push_audience or not s.gmail_push_service_account:
        raise HTTPException(404, "Gmail push is not configured.")
    try:
        key = await asyncio.to_thread(_google_keys.get_signing_key_from_jwt, token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=s.gmail_push_audience,
                            issuer=["https://accounts.google.com", "accounts.google.com"])
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "Invalid token.") from exc
    if claims.get("email") != s.gmail_push_service_account or not claims.get("email_verified"):
        raise HTTPException(401, "Unexpected sender.")
    try:
        note = json.loads(base64.urlsafe_b64decode((await _json(request))["message"]["data"]))
        address = str(note["emailAddress"]).lower()
    except (KeyError, ValueError, TypeError):
        return {"received": True}  # acknowledge, or Pub/Sub redelivers it forever
    for row in await db.scalars(select(Integration).where(Integration.kind == "gmail", Integration.enabled,
                                                          Integration.config["email"].astext == address)):
        await jobs.enqueue(db, "gmail.sync", {"integration_id": str(row.id)}, workspace_id=row.workspace_id, dedupe_key=f"gmail:{row.id}")
    await db.commit()
    return {"received": True}

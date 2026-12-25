from __future__ import annotations

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.serializers import iso
from app.core.config import get_settings
from app.core.permissions import RANK, Admin, Ctx, CurrentUser, Db, Viewer
from app.core.security import decrypt_secrets, encrypt_secrets, make_token, read_token, sha256
from app.database.models import FormKey, Integration, WorkspaceMember
from app.events.publisher import publish
from app.providers.email import gmail
from app.providers.email.base import EmailError
from app.providers.llm.base import LLMError
from app.providers.voice.base import VoiceError
from app.services import jobs
from app.services.email.service import gmail_for
from app.services.lead_intake.service import normalize_phone
from app.services.orchestration.engine import resume_waiting
from app.services.provider_config import (
    AI_KINDS,
    build_llm,
    environment_key,
    get_integration,
    get_llms,
    get_voice,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])
log = logging.getLogger(__name__)
SARVAM_FIELDS = ("org_id", "workspace_id", "agent_id", "agent_version", "connection_id", "phone_number")


class AiKeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=300)


class SarvamIn(BaseModel):
    api_key: str | None = Field(None, max_length=300, description="Leave out to keep the saved key")
    org_id: str = Field(min_length=1, max_length=200)
    workspace_id: str = Field(min_length=1, max_length=200)
    agent_id: str = Field(min_length=1, max_length=200)
    agent_version: int = Field(ge=1)
    connection_id: str = Field(min_length=1, max_length=200)
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def _phone(cls, v: str) -> str:
        if not (n := normalize_phone(v)):
            raise ValueError("Enter a valid phone number")
        return n


class Toggle(BaseModel):
    enabled: bool


class Mailbox(BaseModel):
    mailbox: str = Field(min_length=1, max_length=200)


class FormKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    allowed_origins: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, v: list[str]) -> list[str]:
        out = []
        for raw in v:
            url = httpx.URL(raw.strip())
            if url.scheme not in ("http", "https") or not url.host:
                raise ValueError("Origins look like https://www.example.com")
            out.append(f"{url.scheme}://{url.host}{f':{url.port}' if url.port else ''}")
        return out


async def _row(ctx: Ctx, kind: str) -> Integration:
    row = await get_integration(ctx.db, ctx.ws_id, kind)
    if not row:
        row = Integration(workspace_id=ctx.ws_id, kind=kind, config={}, enabled=True)
        ctx.db.add(row)
    return row


@router.get("")
async def list_integrations(ctx: Viewer):
    s = get_settings()
    g, sar = [await get_integration(ctx.db, ctx.ws_id, k) for k in ("gmail", "sarvam")]
    voice, llms = await get_voice(ctx.db, ctx.ws_id), await get_llms(ctx.db, ctx.ws_id)
    keys = await ctx.db.scalars(select(FormKey).where(FormKey.workspace_id == ctx.ws_id, FormKey.revoked_at.is_(None))
                                .order_by(FormKey.created_at))
    connected = bool(g and g.secrets_encrypted)
    return {
        "gmail": {"available": s.google_configured, "connected": connected, "redirect_uri": s.google_callback,
                  "email": g.config.get("email") if connected else None,
                  "mailbox": g.config.get("mailbox", "INBOX") if connected else None,
                  "last_sync_at": iso(g.last_ok_at) if connected else None, "error": g.last_error if connected else None,
                  "push": bool(connected and g.config.get("watch_expires_at")),
                  "push_error": g.config.get("watch_error") if connected else None, "poll_seconds": s.email_poll_seconds},
        "ai": [{"kind": k, "configured": k in llms, "model": build_llm(k, "").model, "source": llms[k][1] if k in llms else None}
               for k in sorted(AI_KINDS, key=lambda k: k != s.llm_provider)],
        "sarvam": {"configured": not voice.missing, "enabled": voice.enabled and not voice.missing, "missing": voice.missing,
                   "source": voice.source, "last_ok_at": iso(sar.last_ok_at) if sar else None,
                   "error": sar.last_error if sar else None, "has_key": bool(sar and sar.secrets_encrypted),
                   "config": {k: (sar.config.get(k) if sar else None) for k in SARVAM_FIELDS},
                   "webhook_public": s.backend_url.startswith("https://")},
        "website": {"endpoint": f"{s.backend_url}/api/public/enquiries", "keys": [
            {"id": str(k.id), "name": k.name, "prefix": k.prefix, "allowed_origins": k.allowed_origins,
             "last_used_at": iso(k.last_used_at), "created_at": iso(k.created_at)} for k in keys]},
    }


# --- AI ------------------------------------------------------------------------------

@router.put("/ai/{kind}")
async def save_ai_key(kind: Literal["gemini", "groq"], body: AiKeyIn, ctx: Admin):
    key = body.api_key.strip()
    provider = build_llm(kind, key)
    try:
        await provider.check()
    except LLMError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = await _row(ctx, kind)
    row.secrets_encrypted, row.last_ok_at, row.last_error = encrypt_secrets({"api_key": key}), datetime.now(UTC), None
    ctx.audit("integration.saved", kind)
    await ctx.db.flush()
    resumed = await resume_waiting(ctx.db, ctx.ws_id, "ai")
    await publish(ctx.db, ctx.ws_id, "integration.ready", f"{provider.label} is configured")
    await ctx.db.commit()
    return {"resumed": resumed}


@router.post("/ai/{kind}/test")
async def test_ai_key(kind: Literal["gemini", "groq"], ctx: Admin):
    row = await get_integration(ctx.db, ctx.ws_id, kind)
    key = decrypt_secrets(row.secrets_encrypted).get("api_key") if row else environment_key(kind)
    if not key:
        raise HTTPException(409, "Add a key first.")
    try:
        await build_llm(kind, key).check()
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "error": None}


# --- Sarvam --------------------------------------------------------------------------

@router.put("/sarvam")
async def save_sarvam(body: SarvamIn, ctx: Admin):
    """Saves credentials with calling switched off. Turning it on is a separate, deliberate step."""
    row = await _row(ctx, "sarvam")
    old = decrypt_secrets(row.secrets_encrypted)
    key = (body.api_key or "").strip() or old.get("api_key")
    if not key:
        raise HTTPException(422, "Enter the Sarvam API key.")
    row.secrets_encrypted = encrypt_secrets({"api_key": key, "webhook_secret": old.get("webhook_secret") or secrets.token_urlsafe(32)})
    row.config = body.model_dump(exclude={"api_key"})
    row.enabled, row.last_ok_at, row.last_error = False, None, None
    ctx.audit("integration.saved", "sarvam")
    await ctx.db.commit()
    return {"ok": True}


@router.post("/sarvam/test")
async def test_sarvam(ctx: Admin):
    voice = await get_voice(ctx.db, ctx.ws_id)
    if not voice.provider:
        raise HTTPException(409, "Sarvam is not fully configured yet.")
    error = None
    try:
        await voice.provider.check()
    except VoiceError as exc:
        error = str(exc)
    row = await get_integration(ctx.db, ctx.ws_id, "sarvam")
    if row:
        row.last_error = error
        row.last_ok_at = row.last_ok_at if error else datetime.now(UTC)
        await ctx.db.commit()
    return {"ok": error is None, "error": error}


@router.post("/sarvam/toggle")
async def toggle_sarvam(body: Toggle, ctx: Admin):
    row = await get_integration(ctx.db, ctx.ws_id, "sarvam")
    if not row or not row.secrets_encrypted:
        raise HTTPException(409, "Sarvam is configured through the server environment. Set VOICE_ENABLED there."
                            if get_settings().sarvam_api_key else "Add your Sarvam credentials first.")
    if body.enabled and not row.last_ok_at:
        raise HTTPException(409, "Test the connection successfully before turning calling on.")
    row.enabled = body.enabled
    ctx.audit("integration.toggled", "sarvam", enabled=body.enabled)
    await ctx.db.flush()
    resumed = await resume_waiting(ctx.db, ctx.ws_id, "voice") if body.enabled else 0
    await publish(ctx.db, ctx.ws_id, "integration.ready" if body.enabled else "integration.off",
                  f"Calling turned {'on' if body.enabled else 'off'} by {ctx.user.full_name}")
    await ctx.db.commit()
    return {"resumed": resumed}


@router.delete("/{kind}", status_code=204)
async def disconnect(kind: str, ctx: Admin):
    row = await get_integration(ctx.db, ctx.ws_id, kind)
    if not row:
        raise HTTPException(404, "Not connected.")
    if kind == "gmail" and row.secrets_encrypted:
        try:
            if row.config.get("watch_expires_at"):
                await gmail_for(row).stop_watch()
            tokens = decrypt_secrets(row.secrets_encrypted)
            await gmail.revoke(tokens.get("refresh_token") or tokens["access_token"])
        except (EmailError, httpx.HTTPError) as exc:
            log.warning("google token revoke failed: %s", type(exc).__name__)  # our copy is deleted regardless
    await ctx.db.delete(row)
    ctx.audit("integration.disconnected", kind)
    await ctx.db.commit()


# --- Gmail ---------------------------------------------------------------------------

@router.post("/gmail/connect")
async def connect_gmail(ctx: Admin):
    if not get_settings().google_configured:
        raise HTTPException(409, "Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to the server environment first.")
    if ctx.workspace.is_demo:
        raise HTTPException(409, "Real mail is never mixed into the demo workspace. Switch to your own workspace.")
    return {"url": gmail.authorize_url(make_token("gmail", timedelta(minutes=10), ws=str(ctx.ws_id), sub=str(ctx.user.id)))}


@router.get("/gmail/callback", include_in_schema=False)
async def gmail_callback(request: Request, user: CurrentUser, db: Db, state: str = "", code: str = "", error: str = ""):
    page = f"{get_settings().frontend_url}/integrations?gmail="
    claims = read_token(state, "gmail")
    # The state must belong to the person whose browser came back.
    if error or not code or not claims or claims["sub"] != str(user.id):
        return RedirectResponse(page + "cancelled", 303)
    ws_id = uuid.UUID(claims["ws"])
    role = await db.scalar(select(WorkspaceMember.role).where(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.user_id == user.id))
    if not role or RANK[role] < RANK["admin"]:
        return RedirectResponse(page + "cancelled", 303)
    try:
        tokens = await gmail.exchange_code(code)
        if gmail.SCOPE not in tokens.pop("scope", ""):
            return RedirectResponse(page + "scope", 303)

        async def keep(_: dict[str, str]) -> None: ...
        profile = await gmail.GmailProvider(tokens, keep).profile()
    except EmailError:
        return RedirectResponse(page + "failed", 303)
    row = await get_integration(db, ws_id, "gmail") or Integration(workspace_id=ws_id, kind="gmail")
    same = (row.config or {}).get("email") == profile["email"]
    row.secrets_encrypted, row.enabled, row.last_error = encrypt_secrets(tokens), True, None
    row.config = row.config if same else {"email": profile["email"], "mailbox": "INBOX"}
    db.add(row)
    await db.flush()
    await jobs.enqueue(db, "gmail.sync", {"integration_id": str(row.id)}, workspace_id=ws_id, dedupe_key=f"gmail:{row.id}")
    await db.commit()
    return RedirectResponse(page + "connected", 303)


@router.get("/gmail/mailboxes")
async def mailboxes(ctx: Admin):
    row = await get_integration(ctx.db, ctx.ws_id, "gmail")
    if not row or not row.secrets_encrypted:
        raise HTTPException(409, "Gmail is not connected.")
    try:
        return {"items": await gmail_for(row).mailboxes()}
    except EmailError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.put("/gmail/mailbox")
async def set_mailbox(body: Mailbox, ctx: Admin):
    row = await get_integration(ctx.db, ctx.ws_id, "gmail")
    if not row or not row.secrets_encrypted:
        raise HTTPException(409, "Gmail is not connected.")
    row.config = {"email": row.config.get("email"), "mailbox": body.mailbox}
    await jobs.enqueue(ctx.db, "gmail.sync", {"integration_id": str(row.id)}, workspace_id=ctx.ws_id, dedupe_key=f"gmail:{row.id}")
    await ctx.db.commit()
    return {"ok": True}


# --- Website forms -------------------------------------------------------------------

@router.post("/website/keys", status_code=201)
async def create_key(body: FormKeyIn, ctx: Admin):
    key = "pk_live_" + secrets.token_urlsafe(24)
    row = FormKey(workspace_id=ctx.ws_id, name=body.name, prefix=key[:14], key_hash=sha256(key), allowed_origins=body.allowed_origins)
    ctx.db.add(row)
    ctx.audit("form_key.created", body.name)
    await ctx.db.commit()
    return {"id": str(row.id), "key": key}


@router.delete("/website/keys/{key_id}", status_code=204)
async def revoke_key(key_id: uuid.UUID, ctx: Admin):
    (await ctx.get(FormKey, key_id)).revoked_at = datetime.now(UTC)
    ctx.audit("form_key.revoked", key_id)
    await ctx.db.commit()

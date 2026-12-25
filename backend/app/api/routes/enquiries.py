from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Agent, Db, Viewer
from app.core.ratelimit import client_ip, limit
from app.core.security import sha256
from app.database.models import AgentRun, Enquiry, FormKey, Lead, Workspace
from app.events.publisher import lock_workspace, publish
from app.services import demo
from app.services.lead_intake.service import (
    CONSENT_WORDING,
    LeadFields,
    add_enquiry,
    normalize_email,
    normalize_phone,
    record_consent,
    upsert_lead,
)
from app.services.orchestration.engine import start_run

router = APIRouter(tags=["enquiries"])
Optional120 = Annotated[str | None, Field(max_length=120)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100)]


class EnquiryIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=320)
    service: Optional120 = None
    budget: Optional120 = None
    location: Optional120 = None
    preferred_contact_time: Optional120 = None
    message: str = Field(min_length=5, max_length=5000)
    consent_to_call: bool = False
    website: str = Field("", max_length=200, description="Leave empty. Hidden field that only bots fill in.")

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v: object) -> object:
        return (v.strip().replace("\x00", "") or None) if isinstance(v, str) else v

    @field_validator("website", mode="before")
    @classmethod
    def _honeypot(cls, v: object) -> object:
        return v or ""

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v and not normalize_phone(v):
            raise ValueError("Enter a valid phone number, including the country code if it is outside India")
        return normalize_phone(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v and not normalize_email(v):
            raise ValueError("Enter a valid email address")
        return normalize_email(v)

    @model_validator(mode="after")
    def _reachable(self) -> EnquiryIn:
        if not self.phone and not self.email:
            raise ValueError("Enter a phone number or an email address")
        if self.consent_to_call and not self.phone:
            raise ValueError("Add a phone number to request a call")
        return self


async def submit(db: AsyncSession, workspace: Workspace, body: EnquiryIn, key: str, request: Request,
                 channel: str) -> tuple[Lead, AgentRun, bool]:
    await lock_workspace(db, workspace.id)
    previous = await db.scalar(select(Enquiry).where(Enquiry.workspace_id == workspace.id, Enquiry.idempotency_key == f"form:{key}"))
    if previous:
        run = await db.scalar(select(AgentRun).where(AgentRun.enquiry_id == previous.id))
        return await db.get_one(Lead, previous.lead_id), run, False
    lead, created = await upsert_lead(db, workspace, "website_form", LeadFields(
        name=body.name, email=body.email, phone=body.phone, service=body.service, budget=body.budget, location=body.location,
        preferred_contact_time=body.preferred_contact_time, enquiry=body.message))
    enquiry = await add_enquiry(db, lead, "website_form", f"form:{key}", body.message,
                                body.model_dump(exclude={"message", "website"}) | {"channel": channel})
    if body.phone:
        await record_consent(db, lead, body.phone, body.consent_to_call, "website_form", CONSENT_WORDING,
                             enquiry_id=enquiry.id, ip_hash=sha256(f"{workspace.id}:{request.client.host if request.client else ''}"))
    run = await start_run(db, workspace.id, "website_form", body.service or "Website enquiry", "Website enquiry received",
                          lead=lead, enquiry_id=enquiry.id)
    await publish(db, workspace.id, "lead.created" if created else "lead.matched",
                  f"{lead.public_id} created" if created else f"Matched to existing lead {lead.public_id}",
                  run_id=run.id, lead_id=lead.id, result={"lead": lead.public_id, "duplicate": not created})
    return lead, run, created


@router.post("/enquiries", status_code=201)
async def create_enquiry(body: EnquiryIn, request: Request, ctx: Agent, key: IdempotencyKey):
    lead, run, created = await submit(ctx.db, ctx.workspace, body, key, request, "app")
    await ctx.db.commit()
    return {"lead_id": str(lead.id), "lead": lead.public_id, "run_id": str(run.id), "new_lead": created}


@router.get("/enquiries/form")
async def form_config(ctx: Viewer):
    settings = ctx.workspace.settings
    return {"business_name": settings.get("business_name") or ctx.workspace.name, "services": settings.get("services", []),
            "consent_wording": CONSENT_WORDING, "demo": demo.ENQUIRY if ctx.workspace.is_demo else None}


@router.options("/public/enquiries", include_in_schema=False)
async def preflight():
    response = Response(status_code=204)
    response.headers["Access-Control-Allow-Methods"] = "POST"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Form-Key, Idempotency-Key"
    response.headers["Access-Control-Max-Age"] = "600"
    return response


@router.post("/public/enquiries", status_code=202)
async def public_enquiry(body: EnquiryIn, request: Request, db: Db, key: IdempotencyKey,
                         x_form_key: Annotated[str, Header(max_length=100)]):
    """For external websites. Returns a receipt only: it never reveals whether a customer already exists."""
    origin = request.headers.get("origin")
    await limit(f"form-ip:{client_ip(request)}", 10)
    form = await db.scalar(select(FormKey).where(FormKey.key_hash == sha256(x_form_key), FormKey.revoked_at.is_(None)))
    if not form:
        raise HTTPException(401, "Unknown or revoked form key.")
    if form.allowed_origins and origin not in form.allowed_origins:
        raise HTTPException(403, "This website is not on the form key's allowed list.")
    await limit(f"form-key:{form.id}", 60)
    if body.website:
        return {"received": True}
    workspace = await db.get_one(Workspace, form.workspace_id)
    await submit(db, workspace, body, f"{form.id}:{key}", request, "website")
    form.last_used_at = datetime.now(UTC)
    await db.commit()
    return {"received": True}

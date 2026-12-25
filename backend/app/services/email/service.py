"""Mailbox sync and email ingestion."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_secrets, encrypt_secrets
from app.database.models import EmailMessage, Integration
from app.database.session import transaction
from app.events.publisher import publish
from app.providers.email.base import CursorExpired, EmailError, InboundEmail
from app.providers.email.gmail import GmailProvider
from app.services import jobs
from app.services.orchestration.engine import run_lock, start_run

log = logging.getLogger(__name__)
HISTORY_ON_CONNECT = 15


def gmail_for(row: Integration) -> GmailProvider:
    integration_id = row.id

    async def save(tokens: dict[str, str]) -> None:
        async with transaction() as db:
            fresh = await db.get(Integration, integration_id, with_for_update=True)
            if fresh and fresh.secrets_encrypted:
                fresh.secrets_encrypted = encrypt_secrets(tokens)

    return GmailProvider(decrypt_secrets(row.secrets_encrypted), save)


async def ingest(db: AsyncSession, workspace_id: uuid.UUID, provider: str, mail: InboundEmail, *,
                 process: bool = True, is_demo: bool = False) -> uuid.UUID | None:
    """Stores one message and starts its workflow. Returns None if it was already stored."""
    row_id = await db.scalar(insert(EmailMessage).values(
        id=uuid.uuid4(), workspace_id=workspace_id, provider=provider, provider_message_id=mail.provider_message_id,
        thread_id=mail.thread_id, from_name=mail.from_name, from_email=mail.from_email, recipients=mail.recipients,
        subject=mail.subject, snippet=mail.snippet, body_text=mail.body_text, headers=mail.headers,
        attachments=mail.attachments, received_at=mail.received_at, is_read=mail.is_read, is_demo=is_demo,
        processing_status="processing" if process else "stored",
    ).on_conflict_do_nothing(index_elements=["workspace_id", "provider", "provider_message_id"]).returning(EmailMessage.id))
    if row_id and process:
        await process_email(db, await db.get_one(EmailMessage, row_id))
    return row_id


async def process_email(db: AsyncSession, email: EmailMessage, *, forced: bool = False) -> None:
    """`forced` means a person said this is an enquiry, so the relevance filters do not overrule them."""
    email.processing_status = "processing"
    run = await start_run(db, email.workspace_id, "email", email.subject or "(no subject)", "New email detected",
                          email_message_id=email.id)
    if forced:
        run.data = {"forced": True}


async def sync_gmail(integration_id: uuid.UUID) -> None:
    async with run_lock(f"gmail:{integration_id}") as got:
        if not got:
            return
        async with transaction() as db:
            row = await db.get(Integration, integration_id)
            if not row or not row.enabled or not row.secrets_encrypted:
                return
        gmail = gmail_for(row)
        config = dict(row.config)
        mailbox = config.get("mailbox", "INBOX")
        try:
            first = not config.get("cursor")
            if first:
                # Read the cursor before listing, so mail arriving in between is not missed.
                config["cursor"] = (await gmail.profile())["cursor"]
                ids = await gmail.recent_ids(mailbox, HISTORY_ON_CONNECT)
            else:
                try:
                    ids, config["cursor"] = await gmail.new_ids(mailbox, config["cursor"])
                except CursorExpired:
                    # Google keeps history for about a week. Fall back to a dated search.
                    config["cursor"] = (await gmail.profile())["cursor"]
                    since = (row.last_ok_at or datetime.now(UTC)) - timedelta(hours=1)
                    ids = await gmail.recent_ids(mailbox, 500, after=since)
            async with transaction() as db:
                known = set((await db.scalars(select(EmailMessage.provider_message_id).where(
                    EmailMessage.workspace_id == row.workspace_id, EmailMessage.provider_message_id.in_(ids)))).all())
            for message_id in reversed([i for i in ids if i not in known]):
                mail = await gmail.get_message(message_id)
                if mail and mail.from_email != config.get("email"):
                    async with transaction() as db:
                        await ingest(db, row.workspace_id, "gmail", mail, process=not first)
            topic = get_settings().gmail_pubsub_topic
            expires = config.get("watch_expires_at")
            if topic and (not expires or datetime.fromisoformat(expires) < datetime.now(UTC) + timedelta(days=5)):
                try:
                    config["watch_expires_at"] = (await gmail.watch(mailbox, topic)).isoformat()
                    config["watch_error"] = None
                except EmailError as exc:
                    config["watch_error"] = str(exc)  # polling still works
        except EmailError as exc:
            await _sync_failed(integration_id, exc)
            return
        async with transaction() as db:
            fresh = await db.get(Integration, integration_id, with_for_update=True)
            if not fresh or not fresh.secrets_encrypted or fresh.config.get("mailbox", "INBOX") != mailbox:
                return  # disconnected or re-pointed meanwhile
            recovered = first or fresh.last_error
            fresh.config, fresh.last_ok_at, fresh.last_error = config, datetime.now(UTC), None
            if recovered:
                await publish(db, fresh.workspace_id, "email.connected", "Gmail is connected and syncing")


async def _sync_failed(integration_id: uuid.UUID, exc: EmailError) -> None:
    async with transaction() as db:
        row = await db.get(Integration, integration_id, with_for_update=True)
        if not row:
            return
        if row.last_error != str(exc):
            await publish(db, row.workspace_id, "email.sync_failed", str(exc), status="failed")
        row.last_error = str(exc)[:400]
        if exc.reconnect:
            row.enabled = False


async def schedule_syncs() -> None:
    async with transaction() as db:
        for row in await db.scalars(select(Integration).where(Integration.kind == "gmail", Integration.enabled,
                                                              Integration.secrets_encrypted.is_not(None))):
            await jobs.enqueue(db, "gmail.sync", {"integration_id": str(row.id)}, workspace_id=row.workspace_id,
                               dedupe_key=f"gmail:{row.id}")

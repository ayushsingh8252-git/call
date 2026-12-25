"""Relational schema. Every tenant table carries workspace_id and is filtered by it."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UTCDateTime = DateTime(timezone=True)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s",
    })
    type_annotation_map = {datetime: UTCDateTime, dict[str, Any]: JSONB, list[Any]: JSONB, uuid.UUID: UUID(as_uuid=True)}


class Entity:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Touched:
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Tenant:
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)


# --- vocabulary ------------------------------------------------------------

class RunState(enum.StrEnum):
    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    EXTRACTING = "EXTRACTING"
    ANALYSING = "ANALYSING"
    QUALIFIED = "QUALIFIED"
    CHECKING_CALL_ELIGIBILITY = "CHECKING_CALL_ELIGIBILITY"
    WAITING_FOR_CONFIGURATION = "WAITING_FOR_CONFIGURATION"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    CALL_QUEUED = "CALL_QUEUED"
    CALL_INITIATING = "CALL_INITIATING"
    CALL_IN_PROGRESS = "CALL_IN_PROGRESS"
    CALL_COMPLETED = "CALL_COMPLETED"
    OUTCOME_ANALYSIS = "OUTCOME_ANALYSIS"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    HUMAN_HANDOVER = "HUMAN_HANDOVER"
    FOLLOW_UP_REQUIRED = "FOLLOW_UP_REQUIRED"
    CLOSED = "CLOSED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_STATES = {RunState.HUMAN_REVIEW, RunState.HUMAN_HANDOVER, RunState.FOLLOW_UP_REQUIRED,
                   RunState.CLOSED, RunState.FAILED, RunState.CANCELLED}


class CallStatus(enum.StrEnum):
    """`accepted` means the provider took the request. Sarvam reports nothing between
    that and the final result, so the app never claims a phone is ringing."""
    QUEUED = "queued"
    INITIATING = "initiating"
    ACCEPTED = "accepted"
    COMPLETED = "completed"
    NO_ANSWER = "no_answer"
    BUSY = "busy"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


ACTIVE_CALLS = {CallStatus.QUEUED, CallStatus.INITIATING, CallStatus.ACCEPTED}


# --- identity ----------------------------------------------------------------

class User(Entity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))  # unused since sign-in was removed
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")


class Workspace(Entity, Touched, Base):
    __tablename__ = "workspaces"
    name: Mapped[str] = mapped_column(String(120))
    is_demo: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    lead_counter: Mapped[int] = mapped_column(default=1000, server_default="1000")


class WorkspaceMember(Entity, Tenant, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),
                      CheckConstraint("role in ('owner','admin','agent','viewer')", name="role"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))


# --- leads -------------------------------------------------------------------

class Lead(Entity, Touched, Tenant, Base):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("workspace_id", "number"),
        Index("ix_leads_ws_email", "workspace_id", "email"),
        Index("ix_leads_ws_phone", "workspace_id", "phone"),
        Index("ix_leads_ws_created", "workspace_id", "created_at"),
        CheckConstraint("temperature in ('HOT','WARM','COLD','NEEDS_REVIEW')", name="temperature"),
        CheckConstraint("status in ('new','qualified','contacted','human_follow_up','won','lost','closed')", name="status"),
    )
    number: Mapped[int]
    name: Mapped[str | None] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(24))
    service: Mapped[str | None] = mapped_column(String(200))
    budget: Mapped[str | None] = mapped_column(String(120))
    location: Mapped[str | None] = mapped_column(String(200))
    preferred_contact_time: Mapped[str | None] = mapped_column(String(120))
    enquiry: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(80))
    temperature: Mapped[str | None] = mapped_column(String(16))
    summary: Mapped[str | None] = mapped_column(Text)
    next_action: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(24), default="new", server_default="new")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_demo: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    deleted_at: Mapped[datetime | None]

    @property
    def public_id(self) -> str:
        return f"LEAD-{self.number}"


class Enquiry(Entity, Tenant, Base):
    __tablename__ = "enquiries"
    __table_args__ = (UniqueConstraint("workspace_id", "idempotency_key"),)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    email_message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("email_messages.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(24))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)


class ConsentRecord(Entity, Tenant, Base):
    """Append only. The newest row for a lead and phone number decides."""
    __tablename__ = "consent_records"
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    enquiry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("enquiries.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(20))
    granted: Mapped[bool]
    method: Mapped[str] = mapped_column(String(40))
    wording: Mapped[str] = mapped_column(Text)
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Suppression(Entity, Tenant, Base):
    """Opt-outs. A number on this list is never dialled."""
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("workspace_id", "phone"),)
    phone: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(300))


class EmailMessage(Entity, Tenant, Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "provider", "provider_message_id"),
        Index("ix_email_messages_ws_received", "workspace_id", "received_at"),
        Index("ix_email_messages_ws_thread", "workspace_id", "thread_id"),
    )
    provider: Mapped[str] = mapped_column(String(16))
    provider_message_id: Mapped[str] = mapped_column(String(200))
    thread_id: Mapped[str | None] = mapped_column(String(200))
    from_name: Mapped[str | None] = mapped_column(String(200))
    from_email: Mapped[str] = mapped_column(String(320))
    recipients: Mapped[list[Any]] = mapped_column(default=list)
    subject: Mapped[str] = mapped_column(Text, default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    headers: Mapped[dict[str, Any]] = mapped_column(default=dict)
    attachments: Mapped[list[Any]] = mapped_column(default=list)
    received_at: Mapped[datetime]
    is_read: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # stored | processing | processed | ignored | failed
    processing_status: Mapped[str] = mapped_column(String(16), default="stored")
    relevance: Mapped[str | None] = mapped_column(String(40))
    relevance_reason: Mapped[str | None] = mapped_column(String(400))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    is_demo: Mapped[bool] = mapped_column(default=False, server_default=text("false"))


# --- agent -------------------------------------------------------------------

class AgentRun(Entity, Touched, Tenant, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_ws_created", "workspace_id", "created_at"),
                      Index("ix_agent_runs_ws_state", "workspace_id", "state"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    enquiry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("enquiries.id", ondelete="CASCADE"))
    email_message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("email_messages.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(32), default=RunState.RECEIVED)
    resume_state: Mapped[str | None] = mapped_column(String(32))
    steps: Mapped[dict[str, Any]] = mapped_column(default=dict)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    wait_reason: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(String(500))
    paused: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    approved: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    finished_at: Mapped[datetime | None]


class AgentEvent(Base, Tenant):
    """The live feed and its replay log. Ids increase in commit order per workspace."""
    __tablename__ = "agent_events"
    __table_args__ = (Index("ix_agent_events_ws_id", "workspace_id", "id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(String(400))
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)


class LeadAnalysis(Entity, Tenant, Base):
    __tablename__ = "lead_analyses"
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True)
    temperature: Mapped[str] = mapped_column(String(16))
    model_temperature: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float)
    intent: Mapped[str] = mapped_column(String(80))
    summary: Mapped[str] = mapped_column(Text)
    missing_information: Mapped[list[Any]] = mapped_column(default=list)
    recommended_action: Mapped[str] = mapped_column(String(32))
    call_brief: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    policy_notes: Mapped[list[Any]] = mapped_column(default=list)
    provider: Mapped[str] = mapped_column(String(24))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))


class LlmUsage(Entity, Tenant, Base):
    __tablename__ = "llm_usage"
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"))
    purpose: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(40))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    latency_ms: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)


# --- voice -------------------------------------------------------------------

class VoiceCall(Entity, Touched, Tenant, Base):
    __tablename__ = "voice_calls"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        Index("ix_voice_calls_provider_call", "provider", "provider_call_id"),
        # The database itself refuses a second live call to the same lead.
        Index("uq_voice_calls_one_active", "lead_id", unique=True,
              postgresql_where=text("status in ('queued','initiating','accepted')")),
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120))
    attempt_number: Mapped[int] = mapped_column(default=1)
    provider: Mapped[str] = mapped_column(String(24))
    provider_call_id: Mapped[str | None] = mapped_column(String(200))
    interaction_id: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(16), default=CallStatus.QUEUED)
    brief: Mapped[str] = mapped_column(Text, default="")
    initiated_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    duration_seconds: Mapped[float | None]
    outcome: Mapped[str | None] = mapped_column(String(40))
    outcome_summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(String(500))
    recording_available: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    transcript_available: Mapped[bool] = mapped_column(default=False, server_default=text("false"))


class CallEvent(Entity, Tenant, Base):
    __tablename__ = "call_events"
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_calls.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(400))
    dedupe_key: Mapped[str | None] = mapped_column(String(300), unique=True)


class CallTranscript(Entity, Tenant, Base):
    __tablename__ = "call_transcripts"
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("voice_calls.id", ondelete="CASCADE"), unique=True)
    turns: Mapped[list[Any]]


# --- people ------------------------------------------------------------------

class FollowUp(Entity, Touched, Tenant, Base):
    __tablename__ = "follow_ups"
    __table_args__ = (Index("ix_follow_ups_ws_due", "workspace_id", "status", "due_at"),
                      CheckConstraint("status in ('open','done','cancelled')", name="status"))
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    note: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16), default="open")
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    completed_at: Mapped[datetime | None]


class HumanHandover(Entity, Touched, Tenant, Base):
    __tablename__ = "human_handovers"
    __table_args__ = (
        CheckConstraint("status in ('open','accepted','resolved')", name="status"),
        Index("uq_human_handovers_run", "run_id", unique=True),
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"))
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("voice_calls.id", ondelete="SET NULL"))
    reason_code: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(400))
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)
    recommended_action: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), default="open")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    due_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]


# --- integrations and operations ---------------------------------------------

class Integration(Entity, Touched, Tenant, Base):
    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("workspace_id", "kind"),)
    kind: Mapped[str] = mapped_column(String(16))  # gmail | sarvam | gemini | groq
    enabled: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)
    last_ok_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(400))


class FormKey(Entity, Tenant, Base):
    __tablename__ = "form_keys"
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    allowed_origins: Mapped[list[Any]] = mapped_column(default=list)
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class AuditLog(Entity, Tenant, Base):
    __tablename__ = "audit_logs"
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(200), default="")
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Job(Entity, Base):
    """Durable queue. Jobs are written in the same transaction as the state they act on."""
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_ready", "status", "run_at"),
        Index("uq_jobs_dedupe_pending", "dedupe_key", unique=True, postgresql_where=text("status = 'queued'")),
    )
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="queued")
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=5)
    locked_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)


class Heartbeat(Base):
    __tablename__ = "heartbeats"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    beat_at: Mapped[datetime] = mapped_column(server_default=func.now())


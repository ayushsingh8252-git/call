"""Finds the credentials to use: workspace integration first, then environment."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_secrets
from app.database.models import Integration
from app.providers.llm.base import FallbackLLM, HttpLLM, LLMProvider
from app.providers.llm.gemini import GeminiProvider
from app.providers.llm.groq import GroqProvider
from app.providers.voice.base import VoiceProvider
from app.providers.voice.sarvam import SarvamConfig, SarvamProvider


async def get_integration(db: AsyncSession, workspace_id: uuid.UUID, kind: str) -> Integration | None:
    return await db.scalar(select(Integration).where(Integration.workspace_id == workspace_id, Integration.kind == kind))


AI_KINDS = ("gemini", "groq")


def build_llm(kind: str, api_key: str) -> HttpLLM:
    s = get_settings()
    if kind == "groq":
        return GroqProvider(api_key, s.groq_model, s.groq_api_base_url, s.groq_input_usd_per_mtok, s.groq_output_usd_per_mtok)
    return GeminiProvider(api_key, s.gemini_model, s.gemini_api_base_url, s.gemini_input_usd_per_mtok, s.gemini_output_usd_per_mtok)


def environment_key(kind: str) -> str:
    return getattr(get_settings(), f"{kind}_api_key")


async def get_llms(db: AsyncSession, workspace_id: uuid.UUID) -> dict[str, tuple[HttpLLM, str]]:
    """Every AI provider with a key, in the order they are asked, with where the key came from."""
    found: dict[str, tuple[HttpLLM, str]] = {}
    for kind in sorted(AI_KINDS, key=lambda k: k != get_settings().llm_provider):
        row = await get_integration(db, workspace_id, kind)
        if row and row.secrets_encrypted:
            found[kind] = build_llm(kind, decrypt_secrets(row.secrets_encrypted)["api_key"]), "workspace"
        elif key := environment_key(kind):
            found[kind] = build_llm(kind, key), "environment"
    return found


def combine(providers: list[HttpLLM]) -> LLMProvider | None:
    return FallbackLLM(providers) if len(providers) > 1 else providers[0] if providers else None


async def get_llm(db: AsyncSession, workspace_id: uuid.UUID) -> LLMProvider | None:
    return combine([p for p, _ in (await get_llms(db, workspace_id)).values()])


def environment_llm() -> LLMProvider | None:
    """The server's own keys, for work that belongs to no workspace."""
    return combine([build_llm(k, environment_key(k)) for k in sorted(AI_KINDS, key=lambda k: k != get_settings().llm_provider)
                    if environment_key(k)])


@dataclass(slots=True)
class VoiceSetup:
    name: str
    provider: VoiceProvider | None
    enabled: bool
    missing: list[str]
    source: str  # workspace | environment

    @property
    def problem(self) -> str | None:
        if self.provider is None:
            return "Waiting for Sarvam configuration"
        return None if self.enabled else "Calling is switched off in Integrations"


async def get_voice(db: AsyncSession, workspace_id: uuid.UUID) -> VoiceSetup:
    s = get_settings()
    row = await get_integration(db, workspace_id, "sarvam")
    if row and row.secrets_encrypted:
        secrets = decrypt_secrets(row.secrets_encrypted)
        c = row.config
        config = SarvamConfig(
            api_key=secrets.get("api_key", ""), webhook_secret=secrets.get("webhook_secret", ""),
            org_id=c.get("org_id", ""), workspace_id=c.get("workspace_id", ""), agent_id=c.get("agent_id", ""),
            agent_version=c.get("agent_version"), connection_id=c.get("connection_id", ""),
            phone_number=c.get("phone_number", ""), base_url=s.sarvam_api_base_url)
        enabled, source = row.enabled, "workspace"
    else:
        config = SarvamConfig(
            api_key=s.sarvam_api_key, org_id=s.sarvam_org_id, workspace_id=s.sarvam_workspace_id,
            agent_id=s.sarvam_agent_id, agent_version=s.sarvam_agent_version, connection_id=s.sarvam_connection_id,
            phone_number=s.sarvam_phone_number, webhook_secret=s.sarvam_webhook_secret, base_url=s.sarvam_api_base_url)
        enabled, source = s.voice_enabled, "environment"
    missing = config.missing()
    return VoiceSetup("sarvam", None if missing else SarvamProvider(config), enabled, missing, source)

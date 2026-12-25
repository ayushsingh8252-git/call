"""Environment configuration, validated once at startup.

Only the database, JWT secret and encryption key are required. Every provider
credential is optional: a missing one disables that provider, never the app.
"""
from __future__ import annotations

import base64
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_HOSTS = ("localhost", "127.0.0.1")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=() if os.environ.get("PICKUP_IGNORE_ENV_FILE") else (".env", "../.env"), extra="ignore", env_ignore_empty=True)

    app_env: Literal["development", "test", "production"] = "development"
    app_url: str = "http://localhost:3000"
    frontend_url: str = ""
    backend_url: str = "http://localhost:8000"
    log_level: str = "INFO"

    database_url: str
    redis_url: str = ""

    jwt_secret: str = Field(min_length=32)
    encryption_key: str
    # There is no sign-in: whoever can open the app can use it. Production refuses to start until that is accepted.
    allow_open_access: bool = False

    # Asked first. The other one takes over when it fails, if its key is set.
    llm_provider: Literal["gemini", "groq"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_input_usd_per_mtok: float = 1.50
    gemini_output_usd_per_mtok: float = 7.50
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_api_base_url: str = "https://api.groq.com/openai/v1"
    groq_input_usd_per_mtok: float = 0.33
    groq_output_usd_per_mtok: float = 0.71

    email_provider: Literal["gmail"] = "gmail"
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""
    gmail_pubsub_topic: str = ""
    gmail_push_audience: str = ""
    gmail_push_service_account: str = ""
    email_poll_seconds: int = Field(60, ge=15)

    voice_provider: Literal["sarvam"] = "sarvam"
    voice_enabled: bool = False
    sarvam_api_key: str = ""
    sarvam_api_base_url: str = "https://apps.sarvam.ai/api"
    sarvam_org_id: str = ""
    sarvam_workspace_id: str = ""
    sarvam_agent_id: str = ""
    sarvam_agent_version: int | None = None
    sarvam_connection_id: str = ""
    sarvam_phone_number: str = ""
    sarvam_webhook_secret: str = ""

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+asyncpg://" + v[len(prefix):]
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return v

    @field_validator("encryption_key")
    @classmethod
    def _fernet(cls, v: str) -> str:
        try:
            ok = len(base64.urlsafe_b64decode(v)) == 32
        except Exception:
            ok = False
        if not ok:
            raise ValueError("ENCRYPTION_KEY must be a 32-byte urlsafe base64 key (see README)")
        return v

    @model_validator(mode="after")
    def _production(self) -> Settings:
        self.frontend_url = (self.frontend_url or self.app_url).rstrip("/")
        self.backend_url = self.backend_url.rstrip("/")
        if self.app_env == "production":
            for name in ("frontend_url", "backend_url"):
                if not getattr(self, name).startswith("https://"):
                    raise ValueError(f"{name.upper()} must use https in production")
            if not self.allow_open_access:
                raise ValueError("Pickup has no sign-in, so anyone who can reach this server can read every lead. "
                                 "Restrict access in front of it, then set ALLOW_OPEN_ACCESS=true")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_callback(self) -> str:
        return self.google_redirect_uri or f"{self.frontend_url}/api/integrations/gmail/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]

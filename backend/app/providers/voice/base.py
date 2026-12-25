"""What the rest of the app knows about telephony. Nothing here is vendor specific."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

FinalStatus = Literal["completed", "no_answer", "busy", "failed"]


class VoiceError(Exception):
    """Base: message is safe to show to users."""


class CallRejected(VoiceError):
    """The provider definitely did not place the call."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class CallOutcomeUnknown(VoiceError):
    """The request may or may not have been accepted. Must never be retried automatically."""


@dataclass(slots=True)
class CallRequest:
    call_id: str
    to_phone: str
    customer_name: str
    business_name: str
    opening_line: str
    brief: str
    enquiry_summary: str
    approved_information: str
    webhook_url: str


@dataclass(slots=True)
class CallResult:
    provider_call_id: str
    status: FinalStatus
    duration_seconds: float | None = None
    interaction_id: str | None = None
    failure_reason: str | None = None
    transcript: list[dict[str, str]] = field(default_factory=list)
    variables: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CallLogs:
    transcript: list[dict[str, str]]


class VoiceProvider(ABC):
    name: str

    @abstractmethod
    async def initiate_call(self, request: CallRequest) -> str:
        """Places one call and returns the provider's call id."""

    @abstractmethod
    async def get_call_status(self, call_id: str, since: datetime) -> CallResult | None:
        """Final result of a call placed at or after `since`; None while there is none yet."""

    @abstractmethod
    async def handle_webhook(self, payload: dict[str, Any]) -> CallResult:
        """Parses a webhook whose authenticity was already verified. Raises ValueError if malformed."""

    @abstractmethod
    async def get_call_logs(self, call_id: str) -> CallLogs:
        """Transcript for the provider's conversation id."""

    @abstractmethod
    def stream_recording(self, interaction_id: str) -> AsyncIterator[bytes]:
        """Recording audio. Raises VoiceError if there is none."""

    @abstractmethod
    def webhook_url(self, base_url: str, call_id: str) -> str: ...

    @abstractmethod
    def verify_webhook(self, call_id: str, signature: str) -> bool: ...

    @abstractmethod
    async def check(self) -> None:
        """Raises VoiceError if the credentials do not work. Places no call."""

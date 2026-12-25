"""Mailbox interface. A Microsoft Graph adapter would implement this same class."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class EmailError(Exception):
    def __init__(self, message: str, *, reconnect: bool = False) -> None:
        super().__init__(message)
        self.reconnect = reconnect


@dataclass(slots=True)
class InboundEmail:
    provider_message_id: str
    thread_id: str | None
    from_name: str | None
    from_email: str
    recipients: list[str]
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[dict[str, Any]] = field(default_factory=list)
    is_read: bool = False


class EmailProvider(ABC):
    name: str

    @abstractmethod
    async def profile(self) -> dict[str, str]:
        """{"email": ..., "cursor": ...}"""

    @abstractmethod
    async def mailboxes(self) -> list[dict[str, str]]: ...

    @abstractmethod
    async def recent_ids(self, mailbox: str, limit: int, after: datetime | None = None) -> list[str]: ...

    @abstractmethod
    async def new_ids(self, mailbox: str, cursor: str) -> tuple[list[str], str]:
        """Message ids added since `cursor`, and the next cursor. Raises CursorExpired."""

    @abstractmethod
    async def get_message(self, message_id: str) -> InboundEmail | None: ...

    @abstractmethod
    async def watch(self, mailbox: str, topic: str) -> datetime: ...


class CursorExpired(Exception):
    pass

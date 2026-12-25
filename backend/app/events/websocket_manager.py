"""Fans committed events out to WebSocket clients.

Postgres NOTIFY only wakes a connection up. Each one then reads its own rows after
the last id it sent, so reconnects, missed notifications and several API processes
all go through the same ordered replay.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import defaultdict

import asyncpg
from fastapi import WebSocket
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import AgentEvent
from app.database.session import SessionFactory
from app.events.publisher import CHANNEL, serialize_event

log = logging.getLogger(__name__)
PAGE = 200
IDLE_CHECK_SECONDS = 20


class WebSocketManager:
    def __init__(self) -> None:
        self._waiters: dict[str, set[asyncio.Event]] = defaultdict(set)
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._listen(), name="event-listener")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def _wake(self, workspace_id: str | None = None) -> None:
        groups = [self._waiters.get(workspace_id, set())] if workspace_id else list(self._waiters.values())
        for group in groups:
            for waiter in group:
                waiter.set()

    async def _listen(self) -> None:
        dsn = get_settings().database_url.replace("+asyncpg", "")
        while True:
            conn = None
            try:
                conn = await asyncpg.connect(dsn)
                await conn.add_listener(CHANNEL, lambda *a: self._wake(json.loads(a[3])["ws"]))
                self._wake()  # catch up on anything committed while disconnected
                while True:
                    await asyncio.sleep(15)
                    await conn.execute("select 1")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("event listener lost its database connection; retrying", exc_info=True)
                await asyncio.sleep(2)
            finally:
                if conn and not conn.is_closed():
                    conn.terminate()

    async def serve(self, socket: WebSocket, workspace_id: uuid.UUID, after: int) -> None:
        """Replays events after `after`, then streams until the client goes away."""
        waiter = asyncio.Event()
        self._waiters[str(workspace_id)].add(waiter)
        try:
            await socket.send_json({"kind": "hello"})
            while True:
                waiter.clear()
                async with SessionFactory() as db:
                    rows = (await db.scalars(
                        select(AgentEvent).where(AgentEvent.workspace_id == workspace_id, AgentEvent.id > after)
                        .order_by(AgentEvent.id).limit(PAGE))).all()
                for row in rows:
                    await socket.send_json({"kind": "event", "event": serialize_event(row)})
                    after = row.id
                if len(rows) == PAGE:
                    continue
                try:
                    await asyncio.wait_for(waiter.wait(), IDLE_CHECK_SECONDS)
                except TimeoutError:
                    await socket.send_json({"kind": "ping"})
        finally:
            self._waiters[str(workspace_id)].discard(waiter)


manager = WebSocketManager()

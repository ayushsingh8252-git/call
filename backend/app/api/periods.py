"""Periods as the business sees them: whole days in its own time zone, ending now."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.permissions import Ctx
from app.schemas.settings import WorkspaceSettings


def local_now(ctx: Ctx) -> datetime:
    return datetime.now(ZoneInfo(WorkspaceSettings.model_validate(ctx.workspace.settings).timezone))


def starts(now: datetime, days: int) -> datetime:
    """The midnight that begins a period of `days`, counting today."""
    return datetime.combine(now.date() - timedelta(days=days - 1), time(), now.tzinfo)

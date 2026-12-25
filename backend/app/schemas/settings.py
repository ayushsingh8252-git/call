from __future__ import annotations

from datetime import time
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

# Commercial calls to Indian numbers are restricted at night. Workspaces can
# narrow this window but not widen it.
EARLIEST_CALL, LATEST_CALL = time(9, 0), time(21, 0)
Short = Annotated[str, Field(max_length=120)]


class WorkspaceSettings(BaseModel):
    business_name: str = Field("", max_length=120)
    business_description: str = Field("", max_length=1000)
    services: list[Short] = Field(default_factory=list, max_length=30)
    approved_information: str = Field("", max_length=4000)
    timezone: str = "Asia/Kolkata"
    call_start: time = time(10, 0)
    call_end: time = time(19, 0)
    call_days: list[Annotated[int, Field(ge=0, le=6)]] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5], min_length=1)
    auto_call: bool = True
    max_call_attempts: int = Field(2, ge=1, le=3)
    retry_minutes: int = Field(120, ge=30, le=1440)
    stale_hours: int = Field(24, ge=1, le=168)
    recordings_enabled: bool = False
    handover_hours: int = Field(4, ge=1, le=72)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone") from exc
        return v

    @model_validator(mode="after")
    def _window(self) -> WorkspaceSettings:
        if not EARLIEST_CALL <= self.call_start < self.call_end <= LATEST_CALL:
            raise ValueError("Calling hours must fall between 09:00 and 21:00, and start before they end")
        return self

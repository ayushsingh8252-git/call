"""Shapes the model must return. Everything it says is re-checked by code before use."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

Temperature = Literal["HOT", "WARM", "COLD", "NEEDS_REVIEW"]


def _clip(limit: int) -> BeforeValidator:
    """Gemini ignores maxLength, so an answer that is right but long is shortened instead of rejected."""
    return BeforeValidator(lambda v: v[:limit - 1] + "…" if isinstance(v, str) and len(v) > limit else v)


def Text(limit: int, description: str | None = None):  # noqa: N802
    return Annotated[str, _clip(limit), Field(max_length=limit, description=description)]


OptionalText = Annotated[str | None, Field(default=None), _clip(300)]


class Extraction(BaseModel):
    is_business_enquiry: bool = Field(description="True only if a potential or existing customer is asking this business about its products or services")
    category: Literal["enquiry", "follow_up", "complaint", "newsletter", "automated", "spam", "unrelated"]
    category_reason: Text(300, "One short sentence for the operator")
    name: OptionalText
    phone: OptionalText
    service: OptionalText
    budget: OptionalText
    location: OptionalText
    timeline: OptionalText
    preferred_contact_time: OptionalText


class Analysis(BaseModel):
    lead_temperature: Temperature
    confidence: float = Field(ge=0, le=1)
    intent: Text(80, "snake_case, for example buy_property")
    summary: Text(600)
    missing_information: list[Text(80)] = Field(max_length=8)
    recommended_action: Literal["CALL_IF_ELIGIBLE", "HUMAN_REVIEW", "SEND_INFORMATION", "NO_ACTION"]
    call_brief: Text(900, "What to ask and confirm on a short follow-up call")
    explanation: Text(500, "Brief operational reason for the classification, citing the enquiry")


class CallOutcome(BaseModel):
    interest: Literal["strong", "some", "none", "unclear"]
    wants_human: bool
    callback_requested: bool
    callback_time: OptionalText
    asked_not_to_be_called: bool
    complaint_or_sensitive: bool
    unanswered_question: bool = Field(description="The agent could not answer something the customer asked")
    summary: Text(700)
    collected: list[Text(200)] = Field(max_length=12, description="Facts the customer stated")
    next_action: Text(250)

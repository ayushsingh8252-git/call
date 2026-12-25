"""Demo workspace content. Only reachable where workspace.is_demo is true."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from app.providers.email.base import InboundEmail
from app.schemas.settings import WorkspaceSettings

DEMO_SETTINGS = WorkspaceSettings(
    business_name="UrbanNest Properties",
    business_description="Residential real estate agency in Vadodara, Gujarat. Helps buyers find apartments and villas.",
    services=["Apartment purchase", "Villa purchase", "Rental homes", "Property management"],
    approved_information="Office hours are 10 am to 7 pm, Monday to Saturday. Site visits are free and need an appointment. "
                         "Prices and availability change daily and are confirmed by a sales advisor.")

# The number is the example used in Sarvam's own documentation. Demo leads are never dialled.
ENQUIRY: dict[str, Any] = {
    "name": "Rahul Sharma", "email": "rahul@example.com", "phone": "+91 98765 43210", "service": "Apartment purchase",
    "budget": "Around ₹45 lakh", "location": "Vadodara", "preferred_contact_time": "Weekdays after 11 am",
    "message": "I am looking for a 2BHK apartment in Vadodara. My budget is around ₹45 lakh. "
               "I would like to know about available properties."}

EMAILS: dict[str, dict[str, Any]] = {
    "enquiry": {"from_name": "Rahul Sharma", "from_email": "rahul@example.com", "subject": "Looking for a 2BHK in Vadodara",
                "body": ENQUIRY["message"] + "\n\nYou can reach me on +91 98765 43210.\n\nRegards,\nRahul Sharma"},
    "no_phone": {"from_name": "Priya Patel", "from_email": "priya.patel@example.com", "subject": "Villa near Alkapuri?",
                 "body": "Hello,\n\nWe are a family of four and want a 3 bedroom villa near Alkapuri within the next two months. "
                         "Could someone tell me what is on the market?\n\nThank you,\nPriya Patel"},
    "newsletter": {"from_name": "Realty Weekly", "from_email": "editor@realtyweekly.example", "subject": "This week in real estate",
                   "body": "Top stories this week in Indian real estate. Unsubscribe at any time.",
                   "headers": {"list-unsubscribe": "<https://realtyweekly.example/unsubscribe>"}},
}


def demo_email(key: str) -> InboundEmail:
    e = EMAILS[key]
    token = uuid.uuid4().hex
    return InboundEmail(
        provider_message_id=f"demo-{token}", thread_id=f"demo-{token}", from_name=e["from_name"], from_email=e["from_email"],
        recipients=["hello@urbannest.example"], subject=e["subject"], snippet=" ".join(e["body"].split())[:160],
        body_text=e["body"], received_at=datetime.now(UTC), headers=e.get("headers", {}))

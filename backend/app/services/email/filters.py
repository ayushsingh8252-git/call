"""Cheap, certain filters that run before any model call."""
from __future__ import annotations

import re

from app.database.models import EmailMessage

NO_REPLY = re.compile(r"^(no-?reply|do-?not-?reply|mailer-daemon|postmaster|notifications?|bounces?|alerts?)([+\-_.].*)?@", re.I)
QUOTE_START = re.compile(r"^(on .{5,200}wrote:|-{2,} ?original message ?-{2,}|from: .+@.+|_{10,})\s*$", re.I)


def classify_headers(email: EmailMessage) -> tuple[str, str] | None:
    h = email.headers
    if NO_REPLY.match(email.from_email):
        return "automated", "Sent from an unattended address"
    if h.get("auto-submitted", "no").lower() != "no" or "x-autoreply" in h:
        return "automated", "Marked as an automatic reply or notification"
    if h.get("precedence", "").lower() in ("bulk", "junk", "list") or "list-id" in h or "list-unsubscribe" in h:
        return "newsletter", "Sent to a mailing list"
    return None


def strip_quoted(body: str) -> str:
    """Drops the quoted history of a reply, so our own words are not read as the customer's."""
    kept: list[str] = []
    for line in body.splitlines():
        if QUOTE_START.match(line.strip()):
            break
        if not line.lstrip().startswith(">"):
            kept.append(line)
    return "\n".join(kept).strip()

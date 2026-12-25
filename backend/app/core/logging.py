"""JSON logs with secret and personal-data redaction."""
from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime

request_id: ContextVar[str] = ContextVar("request_id", default="-")

_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{10,}"), "[redacted-key]"),
    (re.compile(r"ya29\.[0-9A-Za-z_\-.]+"), "[redacted-token]"),
    (re.compile(r"\bpk_live_[0-9A-Za-z_\-]+"), "[redacted-form-key]"),
    (re.compile(r"(?i)(authorization|x-api-key|x-goog-api-key|api[_-]?key|token|secret|password)(\"?\s*[:=]\s*\"?)[^\s\"&,}]+"),
     r"\1\2[redacted]"),
    (re.compile(r"\+\d{6,}(\d{2})\b"), r"+******\1"),
    (re.compile(r"\b([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})"), r"\1***@\2"),
]


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
            "request_id": request_id.get(),
        }
        for key in ("run_id", "job_id", "workspace_id", "status", "duration_ms", "path", "method"):
            if hasattr(record, key):
                out[key] = getattr(record, key)
        if record.exc_info:
            out["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(out, default=str)


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    # These log full URLs, and ours can carry signed tokens.
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

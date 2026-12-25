from __future__ import annotations

from typing import Any

import httpx

# Tests swap this for httpx.MockTransport, so the real adapters run against documented payloads.
transport: httpx.AsyncBaseTransport | None = None
# Loading the certificate store blocks the event loop for tens of milliseconds, so it happens once.
_tls = httpx.create_ssl_context()


def client(**kwargs: Any) -> httpx.AsyncClient:
    kwargs.setdefault("timeout", httpx.Timeout(20, connect=8))
    return httpx.AsyncClient(transport=transport, verify=_tls, **kwargs)

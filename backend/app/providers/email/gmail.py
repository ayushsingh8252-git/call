"""Gmail over REST with OAuth 2.0. Read-only scope: the app can never send or delete mail."""
from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import getaddresses, parseaddr
from typing import Any
from urllib.parse import urlencode

import httpx
from bs4 import BeautifulSoup

from app.core import http
from app.core.config import get_settings
from app.providers.email.base import CursorExpired, EmailError, EmailProvider, InboundEmail

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
KEEP_HEADERS = {"list-unsubscribe", "list-id", "auto-submitted", "precedence", "reply-to", "x-autoreply",
                "x-auto-response-suppress", "message-id", "in-reply-to"}
MAX_BODY = 20_000

SaveTokens = Callable[[dict[str, str]], Awaitable[None]]


def authorize_url(state: str) -> str:
    s = get_settings()
    return f"{AUTH_URL}?" + urlencode({
        "client_id": s.google_client_id, "redirect_uri": s.google_callback, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})


async def _token_request(data: dict[str, str]) -> dict[str, str]:
    s = get_settings()
    try:
        async with http.client() as client:
            res = await client.post(TOKEN_URL, data={**data, "client_id": s.google_client_id,
                                                     "client_secret": s.google_client_secret})
    except httpx.HTTPError as exc:
        raise EmailError("Could not reach Google to sign in.") from exc
    if res.status_code >= 500:
        raise EmailError(f"Google sign-in is unavailable ({res.status_code}).")
    if not res.is_success:
        raise EmailError("Google refused the sign-in. Connect the account again.", reconnect=True)
    body = res.json()
    expires = datetime.now(UTC) + timedelta(seconds=int(body.get("expires_in", 3600)) - 60)
    return {**{k: body[k] for k in ("access_token", "refresh_token") if k in body}, "expires_at": expires.isoformat(),
            "scope": body.get("scope", "")}


async def exchange_code(code: str) -> dict[str, str]:
    return await _token_request({"grant_type": "authorization_code", "code": code,
                                 "redirect_uri": get_settings().google_callback})


async def revoke(token: str) -> None:
    async with http.client() as client:
        await client.post(REVOKE_URL, data={"token": token})


def _b64(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head", "title"]):
        tag.decompose()
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def parse_message(raw: dict[str, Any]) -> InboundEmail:
    payload = raw.get("payload", {})
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    plain: list[str] = []
    html: list[str] = []
    attachments: list[dict[str, Any]] = []

    def walk(part: dict[str, Any]) -> None:
        body, mime = part.get("body", {}), part.get("mimeType", "")
        if part.get("filename"):
            attachments.append({"name": part["filename"][:200], "mime_type": mime, "size": body.get("size", 0)})
        elif mime == "text/plain" and body.get("data"):
            plain.append(_b64(body["data"]))
        elif mime == "text/html" and body.get("data"):
            html.append(_b64(body["data"]))
        for child in part.get("parts", []):
            walk(child)

    walk(payload)
    text = "\n".join(plain).strip() or html_to_text("\n".join(html))
    name, address = parseaddr(headers.get("from", ""))
    return InboundEmail(
        provider_message_id=raw["id"], thread_id=raw.get("threadId"), from_name=name[:200] or None,
        from_email=(address or "unknown").lower()[:320],
        recipients=[a.lower() for _, a in getaddresses([headers.get("to", ""), headers.get("cc", "")]) if a][:50],
        subject=headers.get("subject", "")[:1000], snippet=BeautifulSoup(raw.get("snippet", ""), "html.parser").get_text()[:300],
        body_text=text.replace("\x00", "")[:MAX_BODY],
        received_at=datetime.fromtimestamp(int(raw.get("internalDate", 0)) / 1000, UTC),
        headers={k: v[:500] for k, v in headers.items() if k in KEEP_HEADERS},
        attachments=attachments, is_read="UNREAD" not in raw.get("labelIds", []))


class GmailProvider(EmailProvider):
    name = "gmail"

    def __init__(self, tokens: dict[str, str], save: SaveTokens) -> None:
        self._tokens = tokens
        self._save = save

    async def _access_token(self, force: bool = False) -> str:
        expires = datetime.fromisoformat(self._tokens["expires_at"])
        if force or expires <= datetime.now(UTC):
            if "refresh_token" not in self._tokens:
                raise EmailError("Google did not grant offline access. Connect the account again.", reconnect=True)
            fresh = await _token_request({"grant_type": "refresh_token",
                                          "refresh_token": self._tokens["refresh_token"]})
            self._tokens = {**self._tokens, **fresh}
            await self._save(self._tokens)
        return self._tokens["access_token"]

    async def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        for force in (False, True):
            token = await self._access_token(force)
            try:
                async with http.client() as client:
                    res = await client.request(method, API + path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
            except httpx.HTTPError as exc:
                raise EmailError(f"Could not reach Gmail ({type(exc).__name__}).") from exc
            if res.status_code != 401:
                return res
        raise EmailError("Gmail access was revoked. Connect the account again.", reconnect=True)

    async def _json(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        res = await self._call(method, path, **kwargs)
        if not res.is_success:
            try:
                detail = res.json()["error"]["message"]
            except Exception:
                detail = ""
            raise EmailError(f"Gmail error {res.status_code}: {str(detail)[:200]}")
        return res.json()

    async def profile(self) -> dict[str, str]:
        p = await self._json("GET", "/profile")
        return {"email": p["emailAddress"], "cursor": str(p["historyId"])}

    async def mailboxes(self) -> list[dict[str, str]]:
        labels = (await self._json("GET", "/labels")).get("labels", [])
        return [{"id": x["id"], "name": x["name"].title() if x["type"] == "system" else x["name"]}
                for x in labels if x["type"] == "user" or x["id"] in ("INBOX", "IMPORTANT", "STARRED")]

    async def recent_ids(self, mailbox: str, limit: int, after: datetime | None = None) -> list[str]:
        params: dict[str, Any] = {"labelIds": mailbox, "maxResults": min(limit, 100)}
        if after:
            params["q"] = f"after:{int(after.timestamp())}"
        ids: list[str] = []
        while len(ids) < limit:
            page = await self._json("GET", "/messages", params=params)
            ids += [m["id"] for m in page.get("messages", [])]
            if not page.get("nextPageToken"):
                break
            params["pageToken"] = page["nextPageToken"]
        return ids[:limit]

    async def new_ids(self, mailbox: str, cursor: str) -> tuple[list[str], str]:
        ids: dict[str, None] = {}
        params: dict[str, Any] = {"startHistoryId": cursor, "historyTypes": "messageAdded", "labelId": mailbox}
        while True:
            res = await self._call("GET", "/history", params=params)
            if res.status_code == 404:
                raise CursorExpired
            if not res.is_success:
                raise EmailError(f"Gmail error {res.status_code} while checking for new mail.")
            page = res.json()
            for entry in page.get("history", []):
                for added in entry.get("messagesAdded", []):
                    if not {"DRAFT", "SENT"} & set(added["message"].get("labelIds", [])):
                        ids[added["message"]["id"]] = None
            cursor = str(page.get("historyId", cursor))
            if not page.get("nextPageToken"):
                return list(ids), cursor
            params["pageToken"] = page["nextPageToken"]

    async def get_message(self, message_id: str) -> InboundEmail | None:
        res = await self._call("GET", f"/messages/{message_id}", params={"format": "full"})
        if res.status_code == 404:
            return None  # deleted before we read it
        if not res.is_success:
            raise EmailError(f"Gmail error {res.status_code} while reading a message.")
        return parse_message(res.json())

    async def watch(self, mailbox: str, topic: str) -> datetime:
        res = await self._json("POST", "/watch", json={"topicName": topic, "labelIds": [mailbox],
                                                       "labelFilterBehavior": "INCLUDE"})
        return datetime.fromtimestamp(int(res["expiration"]) / 1000, UTC)

    async def stop_watch(self) -> None:
        await self._call("POST", "/stop")

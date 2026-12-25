from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def make_token(purpose: str, ttl: timedelta, **claims: Any) -> str:
    now = datetime.now(UTC)
    return jwt.encode({**claims, "purpose": purpose, "iat": now, "exp": now + ttl},
                      get_settings().jwt_secret, algorithm="HS256")


def read_token(token: str, purpose: str) -> dict[str, Any] | None:
    try:
        claims = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return claims if claims.get("purpose") == purpose else None


def encrypt_secrets(values: dict[str, str]) -> str:
    return Fernet(get_settings().encryption_key).encrypt(json.dumps(values).encode()).decode()


def decrypt_secrets(blob: str | None) -> dict[str, str]:
    if not blob:
        return {}
    try:
        return json.loads(Fernet(get_settings().encryption_key).decrypt(blob.encode()))
    except InvalidToken as exc:
        raise RuntimeError("Stored credentials cannot be decrypted. ENCRYPTION_KEY has changed.") from exc


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def sign(value: str, secret: str) -> str:
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def verify_signature(value: str, signature: str, secret: str) -> bool:
    return bool(secret) and hmac.compare_digest(sign(value, secret).encode(), signature.encode())

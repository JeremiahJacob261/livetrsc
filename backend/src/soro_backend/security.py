from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from .config import Settings


class TokenError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class IssuedToken:
    session_id: UUID
    token: str
    expires_at: datetime


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(value + padding)
    except (ValueError, TypeError) as exc:
        raise TokenError("malformed token") from exc


def issue_session_token(
    settings: Settings,
    session_id: UUID | None = None,
    *,
    lifetime_seconds: int = 300,
    now: datetime | None = None,
) -> IssuedToken:
    secret = settings.SESSION_SIGNING_SECRET
    if secret is None:
        raise TokenError("session signing is not configured")
    current = now or datetime.now(UTC)
    expires = current + timedelta(seconds=lifetime_seconds)
    sid = session_id or uuid4()
    payload = json.dumps(
        {"v": 1, "sid": str(sid), "exp": int(expires.timestamp())},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    encoded = _b64encode(payload)
    signature = hmac.new(
        secret.get_secret_value().encode(), encoded.encode(), hashlib.sha256
    ).digest()
    return IssuedToken(sid, f"{encoded}.{_b64encode(signature)}", expires)


def validate_session_token(
    settings: Settings,
    token: str,
    session_id: UUID | None = None,
    *,
    now_timestamp: float | None = None,
) -> UUID:
    secret = settings.SESSION_SIGNING_SECRET
    if secret is None:
        raise TokenError("session signing is not configured")
    try:
        encoded, supplied_signature = token.split(".", 1)
    except ValueError as exc:
        raise TokenError("malformed token") from exc
    expected = hmac.new(
        secret.get_secret_value().encode(), encoded.encode(), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(expected, _b64decode(supplied_signature)):
        raise TokenError("invalid token signature")
    try:
        payload = json.loads(_b64decode(encoded))
        sid = UUID(payload["sid"])
        expires = int(payload["exp"])
        version = int(payload["v"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise TokenError("invalid token payload") from exc
    if version != 1:
        raise TokenError("unsupported token version")
    if expires <= int(now_timestamp if now_timestamp is not None else time.time()):
        raise TokenError("expired token")
    if session_id is not None and not hmac.compare_digest(str(sid), str(session_id)):
        raise TokenError("token is bound to another session")
    return sid


def hash_session_id(session_id: UUID | str) -> str:
    return hashlib.sha256(str(session_id).encode()).hexdigest()[:16]


def origin_allowed(origin: str | None, settings: Settings) -> bool:
    if origin is None:
        return settings.APP_ENV in {"development", "test"}
    normalized = origin.rstrip("/")
    return any(hmac.compare_digest(normalized, allowed) for allowed in settings.ALLOWED_ORIGINS)

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from soro_backend.config import Settings
from soro_backend.protocol import StartMessage, parse_control
from soro_backend.security import TokenError, issue_session_token, validate_session_token


def token_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        AUTH_MODE="token",
        SESSION_SIGNING_SECRET="x" * 32,
        ALLOWED_ORIGINS=["http://testserver"],
    )


def test_protocol_rejects_invalid_pair() -> None:
    with pytest.raises(ValidationError):
        StartMessage.model_validate(
            {
                "type": "start",
                "protocol_version": 1,
                "session_id": str(uuid4()),
                "source_lang": "en",
                "target_lang": "en",
                "sample_rate": 16_000,
                "encoding": "pcm_s16le",
            }
        )


def test_control_messages_are_strict() -> None:
    assert parse_control({"type": "pause"}).type == "pause"
    with pytest.raises(ValidationError):
        parse_control({"type": "pause", "extra": True})


def test_token_binding_expiry_and_signature() -> None:
    settings = token_settings()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    session_id = uuid4()
    issued = issue_session_token(settings, session_id, lifetime_seconds=60, now=now)
    assert (
        validate_session_token(
            settings,
            issued.token,
            session_id,
            now_timestamp=(now + timedelta(seconds=1)).timestamp(),
        )
        == session_id
    )
    with pytest.raises(TokenError, match="expired"):
        validate_session_token(
            settings, issued.token, now_timestamp=(now + timedelta(seconds=61)).timestamp()
        )
    with pytest.raises(TokenError):
        validate_session_token(settings, issued.token + "x", now_timestamp=now.timestamp())


def test_production_refuses_wildcard_and_auth_off() -> None:
    with pytest.raises(ValidationError):
        Settings(APP_ENV="production", AUTH_MODE="off", ALLOWED_ORIGINS=["*"])

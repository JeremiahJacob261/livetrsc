from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from . import PROTOCOL_VERSION

BoundedText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ResumeContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_event_id: int = Field(ge=0, le=2_147_483_647)
    last_committed_source: BoundedText = ""
    last_committed_translation: BoundedText = ""


class StartMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["start"]
    protocol_version: int = PROTOCOL_VERSION
    session_id: UUID
    source_lang: Literal["en", "yo"]
    target_lang: Literal["en", "yo"]
    sample_rate: int
    encoding: str
    resume: ResumeContext | None = None

    @model_validator(mode="after")
    def validate_pair_and_audio(self) -> StartMessage:
        if self.protocol_version != PROTOCOL_VERSION:
            raise ValueError(f"protocol_version must be {PROTOCOL_VERSION}")
        if (self.source_lang, self.target_lang) not in {("en", "yo"), ("yo", "en")}:
            raise ValueError("source_lang and target_lang must be en/yo or yo/en")
        if self.sample_rate != 16_000 or self.encoding != "pcm_s16le":
            raise ValueError("only 16 kHz mono pcm_s16le is supported")
        return self


class PauseMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["pause"]


class ResumeMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["resume"]


class StopMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["stop"]


class PingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ping"]
    timestamp: int | float


class ClientContextMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["client.context"]
    last_event_id: int = Field(ge=0, le=2_147_483_647)


ClientControl = PauseMessage | ResumeMessage | StopMessage | PingMessage | ClientContextMessage


def parse_control(payload: Any) -> ClientControl:
    if not isinstance(payload, dict):
        raise ValueError("control message must be a JSON object")
    message_type = payload.get("type")
    model: type[ClientControl]
    if message_type == "pause":
        model = PauseMessage
    elif message_type == "resume":
        model = ResumeMessage
    elif message_type == "stop":
        model = StopMessage
    elif message_type == "ping":
        model = PingMessage
    elif message_type == "client.context":
        model = ClientContextMessage
    else:
        raise ValueError("unsupported control message type")
    return model.model_validate(payload)


class SessionTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID | None = None
    turnstile_token: Annotated[str, StringConstraints(max_length=4096)] | None = None


class SessionTokenResponse(BaseModel):
    session_id: UUID
    token: str
    expires_at: datetime
    websocket_url: str


IMPORTANT_EVENT_TYPES = {
    "asr.final",
    "translation.final",
    "error",
    "session.completed",
    "server.draining",
}
REPLACEABLE_EVENT_TYPES = {"asr.partial", "translation.partial", "metrics", "flow_control"}

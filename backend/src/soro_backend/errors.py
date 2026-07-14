from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    INVALID_START = "INVALID_START"
    UNSUPPORTED_PROTOCOL = "UNSUPPORTED_PROTOCOL"
    UNSUPPORTED_AUDIO = "UNSUPPORTED_AUDIO"
    INVALID_LANGUAGE_PAIR = "INVALID_LANGUAGE_PAIR"
    FRAME_TOO_LARGE = "FRAME_TOO_LARGE"
    AUDIO_BACKPRESSURE = "AUDIO_BACKPRESSURE"
    CLIENT_TOO_SLOW = "CLIENT_TOO_SLOW"
    MODEL_NOT_READY = "MODEL_NOT_READY"
    MODEL_INFERENCE_FAILED = "MODEL_INFERENCE_FAILED"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    CUDA_OUT_OF_MEMORY = "CUDA_OUT_OF_MEMORY"
    TRANSLATION_FAILED = "TRANSLATION_FAILED"
    SESSION_TIMEOUT = "SESSION_TIMEOUT"
    HEARTBEAT_TIMEOUT = "HEARTBEAT_TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    UNAUTHORIZED = "UNAUTHORIZED"
    ORIGIN_NOT_ALLOWED = "ORIGIN_NOT_ALLOWED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


@dataclass(slots=True)
class SoroError(Exception):
    code: ErrorCode
    public_message: str
    close_code: int = 1011
    retryable: bool = False
    detail: str | None = None

    def as_event(self, event_id: int) -> dict[str, Any]:
        return {
            "type": "error",
            "event_id": event_id,
            "code": self.code.value,
            "message": self.public_message,
            "retryable": self.retryable,
        }


def invalid_start(message: str = "The start message is invalid.") -> SoroError:
    return SoroError(ErrorCode.INVALID_START, message, close_code=1008)

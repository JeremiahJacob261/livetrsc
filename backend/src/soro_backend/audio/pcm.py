from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from ..errors import ErrorCode, SoroError

SAMPLE_RATE = 16_000
SAMPLE_WIDTH_BYTES = 2
VAD_FRAME_MS = 20
VAD_FRAME_BYTES = SAMPLE_RATE * SAMPLE_WIDTH_BYTES * VAD_FRAME_MS // 1000


def validate_pcm_message(data: bytes, *, max_bytes: int) -> None:
    if not data or len(data) % SAMPLE_WIDTH_BYTES:
        raise SoroError(
            ErrorCode.UNSUPPORTED_AUDIO,
            "Audio frames must contain signed 16-bit little-endian PCM.",
            close_code=1008,
        )
    if len(data) > max_bytes:
        raise SoroError(
            ErrorCode.FRAME_TOO_LARGE,
            "The audio frame exceeds the configured size limit.",
            close_code=1009,
        )
    if len(data) < VAD_FRAME_BYTES or len(data) % VAD_FRAME_BYTES:
        raise SoroError(
            ErrorCode.UNSUPPORTED_AUDIO,
            "Audio messages must contain a whole number of 20 ms PCM frames.",
            close_code=1008,
        )


def split_vad_frames(data: bytes) -> tuple[bytes, ...]:
    return tuple(
        data[offset : offset + VAD_FRAME_BYTES] for offset in range(0, len(data), VAD_FRAME_BYTES)
    )


def pcm16le_to_float32(data: bytes) -> NDArray[np.float32]:
    samples = np.frombuffer(data, dtype="<i2")
    return samples.astype(np.float32) / np.float32(32768.0)


def pcm_duration_ms(data: bytes) -> int:
    return len(data) * 1000 // (SAMPLE_RATE * SAMPLE_WIDTH_BYTES)

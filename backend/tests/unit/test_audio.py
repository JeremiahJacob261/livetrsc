from __future__ import annotations

import numpy as np
import pytest

from soro_backend.audio.pcm import (
    VAD_FRAME_BYTES,
    pcm16le_to_float32,
    split_vad_frames,
    validate_pcm_message,
)
from soro_backend.audio.ring_buffer import ByteRingBuffer
from soro_backend.errors import ErrorCode, SoroError


def test_pcm_validation_and_conversion() -> None:
    frame = (b"\x00\x80" + b"\xff\x7f") * (VAD_FRAME_BYTES // 4)
    validate_pcm_message(frame, max_bytes=1280)
    samples = pcm16le_to_float32(frame)
    assert samples.dtype == np.float32
    assert samples[0] == -1.0
    assert samples[1] == pytest.approx(32767 / 32768)


@pytest.mark.parametrize("value", [b"", b"\x00", b"\x00\x00" * 100])
def test_pcm_rejects_invalid_boundaries(value: bytes) -> None:
    with pytest.raises(SoroError) as error:
        validate_pcm_message(value, max_bytes=1280)
    assert error.value.code == ErrorCode.UNSUPPORTED_AUDIO


def test_pcm_rejects_large_frame(pcm_frame: bytes) -> None:
    with pytest.raises(SoroError) as error:
        validate_pcm_message(pcm_frame * 3, max_bytes=1280)
    assert error.value.code == ErrorCode.FRAME_TOO_LARGE


def test_split_vad_frames(pcm_frame: bytes) -> None:
    assert split_vad_frames(pcm_frame * 2) == (pcm_frame, pcm_frame)


def test_ring_buffer_trims_exact_oldest_bytes() -> None:
    ring = ByteRingBuffer(6)
    ring.append(b"abc")
    ring.append(b"defg")
    assert ring.bytes() == b"bcdefg"
    ring.append(b"012345678")
    assert ring.bytes() == b"345678"
    ring.clear()
    assert len(ring) == 0

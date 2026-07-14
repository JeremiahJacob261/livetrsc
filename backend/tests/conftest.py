from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from soro_backend.api import create_app
from soro_backend.config import Settings
from soro_backend.lifespan import RuntimeState
from soro_backend.models import FakeModelSet


class AlwaysSpeech:
    def is_speech(self, frame: bytes, sample_rate: int) -> bool:
        return True


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        ALLOWED_ORIGINS=["http://testserver"],
        AUTH_MODE="off",
        USE_FAKE_MODELS=True,
        VAD_SPEECH_START_MS=20,
        VAD_MIN_SPEECH_MS=20,
        VAD_FINAL_SILENCE_MS=100,
        STABILITY_MS=100,
        TRANSLATION_MIN_INTERVAL_MS=300,
        TRANSLATION_MIN_NEW_TOKENS=4,
    )


@pytest.fixture
def runtime() -> RuntimeState:
    state = RuntimeState(models=FakeModelSet())
    state.vad_detector_factory = lambda _mode: AlwaysSpeech()
    return state


@pytest.fixture
def client(test_settings: Settings, runtime: RuntimeState) -> Iterator[TestClient]:
    with TestClient(create_app(runtime, test_settings)) as test_client:
        yield test_client


@pytest.fixture
def pcm_frame() -> bytes:
    return b"\x01\x00" * 320


def start_message(
    source: str = "en", *, resume: dict[str, object] | None = None
) -> dict[str, object]:
    target = "yo" if source == "en" else "en"
    message: dict[str, object] = {
        "type": "start",
        "protocol_version": 1,
        "session_id": "6b17f1ce-13ad-4f6e-b03d-84af96787ca5",
        "source_lang": source,
        "target_lang": target,
        "sample_rate": 16_000,
        "encoding": "pcm_s16le",
    }
    if resume is not None:
        message["resume"] = resume
    return message

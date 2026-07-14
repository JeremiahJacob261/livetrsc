from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from soro_backend.api import create_app
from soro_backend.config import Settings
from soro_backend.errors import ErrorCode, SoroError
from soro_backend.lifespan import RuntimeState
from soro_backend.models import FakeModelSet, UnreadyModelSet
from soro_backend.protocol import StartMessage
from soro_backend.streaming.session import StreamingSession
from soro_backend.translation.afrinllb import DeterministicFakeTranslator
from tests.conftest import AlwaysSpeech, start_message
from tests.integration.test_websocket import receive_until, send_frames


def make_runtime(models: FakeModelSet) -> RuntimeState:
    runtime = RuntimeState(models=models)
    runtime.vad_detector_factory = lambda _mode: AlwaysSpeech()
    return runtime


def test_asr_failure_is_typed(test_settings: Settings, pcm_frame: bytes) -> None:
    runtime = make_runtime(FakeModelSet(asr_fail_after=1))
    with TestClient(create_app(runtime, test_settings)) as client:
        with client.websocket_connect(
            "/v1/stream", headers={"origin": "http://testserver"}
        ) as websocket:
            websocket.send_json(start_message())
            websocket.receive_json()
            send_frames(websocket, pcm_frame, 16)
            error = receive_until(websocket, {"error"})[-1]
            assert error["code"] == "MODEL_INFERENCE_FAILED"


def test_final_translation_retries_once(test_settings: Settings, pcm_frame: bytes) -> None:
    translator = DeterministicFakeTranslator(fail_final_once=True)
    runtime = make_runtime(FakeModelSet(translator=translator))
    with TestClient(create_app(runtime, test_settings)) as client:
        with client.websocket_connect(
            "/v1/stream", headers={"origin": "http://testserver"}
        ) as websocket:
            websocket.send_json(start_message())
            websocket.receive_json()
            send_frames(websocket, pcm_frame, 12)
            websocket.send_json({"type": "stop"})
            events = receive_until(
                websocket, {"asr.final", "translation.final", "session.completed"}
            )
            assert not any(event.get("code") == "TRANSLATION_FAILED" for event in events)
            assert translator.calls == 2


def test_model_readiness_failure_returns_503(test_settings: Settings) -> None:
    runtime = RuntimeState(models=UnreadyModelSet())
    with TestClient(create_app(runtime, test_settings)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["ready"] is False


class MinimalWebSocket:
    application_state = None


@pytest.mark.asyncio
async def test_audio_backpressure_is_explicit(test_settings: Settings, pcm_frame: bytes) -> None:
    runtime = make_runtime(FakeModelSet())
    runtime.configure_slots(2)
    start = StartMessage.model_validate(start_message())
    session = StreamingSession(MinimalWebSocket(), start, test_settings, runtime)  # type: ignore[arg-type]
    for _ in range(session.audio_queue.maxsize):
        session.audio_queue.put_nowait(object())  # type: ignore[arg-type]
    with pytest.raises(SoroError) as error:
        await session._receive_audio(pcm_frame)
    assert error.value.code == ErrorCode.AUDIO_BACKPRESSURE
    runtime.inference.close()


@pytest.mark.asyncio
async def test_heartbeat_timeout_is_typed(test_settings: Settings) -> None:
    runtime = make_runtime(FakeModelSet())
    runtime.configure_slots(2)
    session = StreamingSession(
        MinimalWebSocket(),  # type: ignore[arg-type]
        StartMessage.model_validate(start_message()),
        test_settings,
        runtime,
    )
    object.__setattr__(session.settings, "HEARTBEAT_INTERVAL_SECONDS", 0.001)
    object.__setattr__(session.settings, "HEARTBEAT_TIMEOUT_SECONDS", 0.001)
    session._last_client_activity -= 1
    with pytest.raises(SoroError) as error:
        await session._heartbeat()
    assert error.value.code == ErrorCode.HEARTBEAT_TIMEOUT
    runtime.inference.close()


@pytest.mark.asyncio
async def test_draining_notifies_sessions(runtime: RuntimeState) -> None:
    notified = asyncio.Event()

    class Session:
        async def notify_draining(self) -> None:
            notified.set()

    runtime.active_sessions.add(Session())
    await runtime.begin_draining()
    assert runtime.accepting is False
    assert notified.is_set()
    runtime.inference.close()

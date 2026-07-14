from __future__ import annotations

from collections.abc import Iterable

import pytest
from fastapi.testclient import TestClient

from tests.conftest import start_message


def receive_until(
    websocket: object, wanted: Iterable[str], limit: int = 40
) -> list[dict[str, object]]:
    expected = set(wanted)
    events: list[dict[str, object]] = []
    for _ in range(limit):
        event = websocket.receive_json()  # type: ignore[attr-defined]
        events.append(event)
        if expected.issubset({str(item["type"]) for item in events}):
            return events
    raise AssertionError(f"did not receive {expected}; got {[event['type'] for event in events]}")


def send_frames(websocket: object, frame: bytes, count: int) -> None:
    remaining = count
    while remaining:
        batch = min(4, remaining)
        websocket.send_bytes(frame * batch)  # type: ignore[attr-defined]
        remaining -= batch


def test_english_partial_translation_and_graceful_stop(
    client: TestClient, pcm_frame: bytes
) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(start_message("en"))
        ready = websocket.receive_json()
        assert ready["type"] == "session.ready"
        assert ready["event_id"] == 1

        send_frames(websocket, pcm_frame, 16)
        first_partial = receive_until(websocket, {"asr.partial"})
        send_frames(websocket, pcm_frame, 4)
        partial_events = [
            *first_partial,
            *receive_until(websocket, {"asr.partial", "translation.partial"}),
        ]
        asr_partial = [event for event in partial_events if event["type"] == "asr.partial"][-1]
        assert asr_partial["stable_text"]
        translation_partial = next(
            event for event in partial_events if event["type"] == "translation.partial"
        )
        assert translation_partial["source_segment_id"]

        websocket.send_json({"type": "stop"})
        final_events = receive_until(
            websocket, {"asr.final", "translation.final", "session.completed"}
        )
        source = next(event for event in final_events if event["type"] == "asr.final")
        translation = next(event for event in final_events if event["type"] == "translation.final")
        assert source["segment_id"] == translation["segment_id"]
        event_ids = [int(event["event_id"]) for event in [*partial_events, *final_events]]
        assert event_ids == sorted(event_ids)
        assert len({source["segment_id"]}) == 1


def test_yoruba_session_is_progressive(client: TestClient, pcm_frame: bytes) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(start_message("yo"))
        assert websocket.receive_json()["type"] == "session.ready"
        send_frames(websocket, pcm_frame, 40)
        events = receive_until(websocket, {"asr.partial"})
        partial = next(event for event in events if event["type"] == "asr.partial")
        assert "àárọ̀" in str(partial["text"])
        websocket.send_json({"type": "stop"})
        finals = receive_until(websocket, {"asr.final", "translation.final", "session.completed"})
        assert any("àárọ̀" in str(event.get("text", "")) for event in finals)


def test_pause_resume_and_ping(client: TestClient) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(start_message())
        websocket.receive_json()
        websocket.send_json({"type": "pause"})
        assert receive_until(websocket, {"session.paused"})[-1]["type"] == "session.paused"
        websocket.send_json({"type": "resume"})
        assert receive_until(websocket, {"session.resumed"})[-1]["type"] == "session.resumed"
        websocket.send_json({"type": "ping", "timestamp": 123})
        pong = receive_until(websocket, {"pong"})[-1]
        assert pong["timestamp"] == 123
        websocket.send_json({"type": "stop"})
        receive_until(websocket, {"session.completed"})


def test_resume_continues_event_ids_without_replaying_context(client: TestClient) -> None:
    resume = {
        "last_event_id": 18,
        "last_committed_source": "Already shown source.",
        "last_committed_translation": "Ìtumọ̀ tí a ti fihàn.",
    }
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(start_message(resume=resume))
        ready = websocket.receive_json()
        resumed = websocket.receive_json()
        assert ready["event_id"] == 19
        assert ready["resumed"] is True
        assert resumed["type"] == "session.resumed"
        assert resumed["event_id"] == 20
        websocket.send_json({"type": "stop"})
        events = receive_until(websocket, {"session.completed"})
        assert all("Already shown" not in str(event) for event in events)


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"type": "start"}, "INVALID_LANGUAGE_PAIR"),
        ({**start_message(), "protocol_version": 2}, "UNSUPPORTED_PROTOCOL"),
        ({**start_message(), "target_lang": "en"}, "INVALID_LANGUAGE_PAIR"),
        ({**start_message(), "sample_rate": 48_000}, "UNSUPPORTED_AUDIO"),
    ],
)
def test_invalid_start_messages(client: TestClient, payload: dict[str, object], code: str) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(payload)
        assert websocket.receive_json()["code"] == code


def test_malformed_json_and_binary_before_start(client: TestClient, pcm_frame: bytes) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_text("{")
        assert websocket.receive_json()["code"] == "INVALID_START"
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_bytes(pcm_frame)
        assert websocket.receive_json()["code"] == "INVALID_START"


def test_invalid_audio_after_start(client: TestClient) -> None:
    with client.websocket_connect(
        "/v1/stream", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json(start_message())
        websocket.receive_json()
        websocket.send_bytes(b"odd")
        error = receive_until(websocket, {"error"})[-1]
        assert error["code"] == "UNSUPPORTED_AUDIO"


def test_health_version_and_metrics(client: TestClient) -> None:
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True
    assert client.get("/version").json()["protocol_version"] == 1
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "soro_active_sessions" in metrics.text

from __future__ import annotations

from collections import deque

from soro_backend.audio.vad import VADSegmenter


class ScriptedDetector:
    def __init__(self, values: list[bool]) -> None:
        self.values = deque(values)

    def is_speech(self, frame: bytes, sample_rate: int) -> bool:
        return self.values.popleft()


def test_vad_start_preroll_and_silence_finalization(pcm_frame: bytes) -> None:
    detector = ScriptedDetector([False, True, True, True, False, False])
    vad = VADSegmenter(
        detector,
        speech_start_ms=40,
        final_silence_ms=40,
        min_speech_ms=40,
        preroll_ms=20,
    )
    assert not vad.process(pcm_frame).speech_started
    assert not vad.process(pcm_frame).speech_started
    started = vad.process(pcm_frame)
    assert started.speech_started
    assert len(started.frames) == 3
    vad.process(pcm_frame)
    vad.process(pcm_frame)
    ended = vad.process(pcm_frame)
    assert ended.phrase_ended
    assert ended.useful
    assert ended.reason == "silence"


def test_vad_hard_max_segment(pcm_frame: bytes) -> None:
    vad = VADSegmenter(
        ScriptedDetector([True] * 6),
        speech_start_ms=20,
        final_silence_ms=1000,
        max_segment_seconds=0.1,
        min_speech_ms=20,
        preroll_ms=0,
    )
    results = [vad.process(pcm_frame) for _ in range(5)]
    assert results[-1].phrase_ended
    assert results[-1].reason == "max_duration"

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Protocol

from .pcm import SAMPLE_RATE, VAD_FRAME_MS


class VoiceDetector(Protocol):
    def is_speech(self, frame: bytes, sample_rate: int) -> bool: ...


class WebRtcVoiceDetector:
    def __init__(self, mode: int) -> None:
        import webrtcvad

        self._vad = webrtcvad.Vad(mode)

    def is_speech(self, frame: bytes, sample_rate: int = SAMPLE_RATE) -> bool:
        return bool(self._vad.is_speech(frame, sample_rate))


@dataclass(frozen=True, slots=True)
class VADResult:
    frames: tuple[bytes, ...] = ()
    speech_started: bool = False
    phrase_ended: bool = False
    useful: bool = False
    reason: str | None = None


class VADSegmenter:
    def __init__(
        self,
        detector: VoiceDetector,
        *,
        speech_start_ms: int = 100,
        final_silence_ms: int = 600,
        max_segment_seconds: float = 15.0,
        min_speech_ms: int = 200,
        preroll_ms: int = 200,
    ) -> None:
        self.detector = detector
        self.start_frames = max(1, speech_start_ms // VAD_FRAME_MS)
        self.silence_frames = max(1, final_silence_ms // VAD_FRAME_MS)
        self.max_frames = max(1, int(max_segment_seconds * 1000 / VAD_FRAME_MS))
        self.min_speech_frames = max(1, min_speech_ms // VAD_FRAME_MS)
        self._preroll: deque[bytes] = deque(maxlen=max(0, preroll_ms // VAD_FRAME_MS))
        self._candidate: list[bytes] = []
        self._active = False
        self._speech_count = 0
        self._silence_count = 0
        self._segment_frames = 0

    @property
    def active(self) -> bool:
        return self._active

    def process(self, frame: bytes) -> VADResult:
        speech = self.detector.is_speech(frame, SAMPLE_RATE)
        if not self._active:
            if speech:
                self._candidate.append(frame)
                if len(self._candidate) >= self.start_frames:
                    initial = tuple(self._preroll) + tuple(self._candidate)
                    self._preroll.clear()
                    self._candidate.clear()
                    self._active = True
                    self._speech_count = self.start_frames
                    self._segment_frames = len(initial)
                    return VADResult(initial, speech_started=True)
                return VADResult()
            for candidate in self._candidate:
                self._preroll.append(candidate)
            self._candidate.clear()
            self._preroll.append(frame)
            return VADResult()

        self._segment_frames += 1
        if speech:
            self._speech_count += 1
            self._silence_count = 0
        else:
            self._silence_count += 1

        ended = self._silence_count >= self.silence_frames
        reason = "silence" if ended else None
        if self._segment_frames >= self.max_frames:
            ended = True
            reason = "max_duration"
        if not ended:
            return VADResult((frame,))

        useful = self._speech_count >= self.min_speech_frames
        result = VADResult((frame,), phrase_ended=True, useful=useful, reason=reason)
        self.reset()
        return result

    def finalize(self) -> VADResult:
        if not self._active:
            self.reset()
            return VADResult()
        useful = self._speech_count >= self.min_speech_frames
        self.reset()
        return VADResult(phrase_ended=True, useful=useful, reason="client_stop")

    def reset(self) -> None:
        self._preroll.clear()
        self._candidate.clear()
        self._active = False
        self._speech_count = 0
        self._silence_count = 0
        self._segment_frames = 0

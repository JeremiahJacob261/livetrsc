from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from .asr.base import ASRAdapter
from .audio.vad import VoiceDetector, WebRtcVoiceDetector
from .metrics import Metrics
from .streaming.supervisor import InferenceScheduler
from .translation.afrinllb import TranslatorAdapter


class ModelSet(Protocol):
    ready: bool
    model_revisions: dict[str, str]
    startup_duration_seconds: float | None
    gpu_type: str | None

    def create_asr(self, source_lang: str) -> ASRAdapter: ...

    @property
    def translator(self) -> TranslatorAdapter: ...


@dataclass(slots=True)
class RuntimeState:
    models: ModelSet
    metrics: Metrics = field(default_factory=Metrics)
    accepting: bool = True
    build_timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    active_sessions: set[Any] = field(default_factory=set)
    session_slots: asyncio.Semaphore | None = None
    inference: InferenceScheduler = field(default_factory=InferenceScheduler)
    vad_detector_factory: Callable[[int], VoiceDetector] = WebRtcVoiceDetector

    def configure_slots(self, count: int) -> None:
        self.session_slots = asyncio.Semaphore(count)

    async def begin_draining(self) -> None:
        self.accepting = False
        if not self.active_sessions:
            return
        await asyncio.gather(
            *(session.notify_draining() for session in tuple(self.active_sessions)),
            return_exceptions=True,
        )

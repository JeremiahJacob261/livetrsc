from __future__ import annotations

import time

import numpy as np
from numpy.typing import NDArray

from .base import ASRAdapter, ASRResult


class DeterministicFakeASR(ASRAdapter):
    native_streaming = False

    def __init__(self, language: str, *, fail_after: int | None = None) -> None:
        self.language = language
        self.inference_interval_ms = 80 if language == "en" else 640
        self.fail_after = fail_after
        self.calls = 0
        self.closed = False
        self.script = (
            ["hello", "hello world", "hello world from Soro"]
            if language == "en"
            else ["ẹ kú", "ẹ kú àárọ̀", "ẹ kú àárọ̀ láti Sọ̀rọ̀"]
        )

    def infer(self, audio: NDArray[np.float32], *, final: bool = False) -> ASRResult:
        started = time.perf_counter()
        self.calls += 1
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise RuntimeError("injected ASR failure")
        index = min(max(0, int(audio.size / 320) - 1), len(self.script) - 1)
        text = self.script[-1] if final else self.script[index]
        return ASRResult(text, (time.perf_counter() - started) * 1000, audio.size / 16_000)

    def reset_phrase(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

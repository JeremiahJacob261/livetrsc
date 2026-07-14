from __future__ import annotations

import re
from threading import Lock
from time import perf_counter
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .base import ASRAdapter, ASRResult
from .parakeet import _hypothesis_text, _torch_inference_mode
from .stability import normalize_text

_LANGUAGE_TAG = re.compile(r"<[^>]+>")


def remove_language_tokens(value: str) -> str:
    return normalize_text(_LANGUAGE_TAG.sub("", value))


class SBPNStreamingAdapter(ASRAdapter):
    """Honest overlapping rolling-buffer inference; SBPN is not cache-aware streaming."""

    language = "yo"
    native_streaming = False

    def __init__(
        self,
        model: Any,
        model_lock: Lock,
        *,
        inference_interval_ms: int = 800,
        context_seconds: float = 5.0,
    ) -> None:
        self.model = model
        self.model_lock = model_lock
        self.inference_interval_ms = inference_interval_ms
        self.context_seconds = context_seconds

    def infer(self, audio: NDArray[np.float32], *, final: bool = False) -> ASRResult:
        max_samples = int(self.context_seconds * 16_000)
        window = audio if final else audio[-max_samples:]
        started = perf_counter()
        with self.model_lock:
            with _torch_inference_mode():
                outputs = self.model.transcribe(
                    [window], batch_size=1, return_hypotheses=True, verbose=False
                )
        text = remove_language_tokens(_hypothesis_text(outputs[0]))
        return ASRResult(text, (perf_counter() - started) * 1000, window.size / 16_000)

    def reset_phrase(self) -> None:
        return None

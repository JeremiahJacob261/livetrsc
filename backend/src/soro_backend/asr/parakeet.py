from __future__ import annotations

from threading import Lock
from time import perf_counter
from typing import Any

import numpy as np
from numpy.typing import NDArray

from .base import ASRAdapter, ASRResult
from .stability import normalize_text


def _hypothesis_text(output: Any) -> str:
    if isinstance(output, str):
        return normalize_text(output)
    text = getattr(output, "text", None)
    if isinstance(text, str):
        return normalize_text(text)
    raise TypeError("NeMo returned an unsupported transcription result")


class ParakeetStreamingAdapter(ASRAdapter):
    """Rolling buffered Parakeet adapter.

    NeMo 2.7 exposes the model's stateful decoder through batch-oriented example
    scripts, not a stable session API. This adapter therefore recomputes a bounded
    left/chunk/right window with in-memory NumPy audio. `native_streaming` remains
    false so operators do not mistake it for cache-aware decoding.
    """

    language = "en"
    native_streaming = False

    def __init__(
        self,
        model: Any,
        model_lock: Lock,
        *,
        chunk_seconds: float = 0.08,
        right_context_seconds: float = 0.24,
        left_context_seconds: float = 5.6,
    ) -> None:
        self.model = model
        self.model_lock = model_lock
        self.inference_interval_ms = round(chunk_seconds * 1000)
        self.right_context_seconds = right_context_seconds
        self.left_context_seconds = left_context_seconds

    def infer(self, audio: NDArray[np.float32], *, final: bool = False) -> ASRResult:
        max_samples = int((self.left_context_seconds + self.right_context_seconds) * 16_000)
        window = audio if final else audio[-max_samples:]
        started = perf_counter()
        with self.model_lock:
            with _torch_inference_mode():
                outputs = self.model.transcribe(
                    [window], batch_size=1, return_hypotheses=True, verbose=False
                )
        text = _hypothesis_text(outputs[0])
        return ASRResult(text, (perf_counter() - started) * 1000, window.size / 16_000)

    def reset_phrase(self) -> None:
        return None


class _torch_inference_mode:
    def __enter__(self) -> Any:
        import torch

        self._context = torch.inference_mode()
        return self._context.__enter__()

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self._context.__exit__(exc_type, exc, traceback)

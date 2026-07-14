from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True)
class ASRResult:
    text: str
    inference_ms: float
    audio_seconds: float


class ASRAdapter(ABC):
    language: str
    native_streaming: bool = False
    inference_interval_ms: int

    @abstractmethod
    def infer(self, audio: NDArray[np.float32], *, final: bool = False) -> ASRResult:
        """Run blocking inference over the current phrase/window."""

    @abstractmethod
    def reset_phrase(self) -> None:
        """Reset phrase-local decoder state while retaining bounded acoustic context."""

    def close(self) -> None:
        return None

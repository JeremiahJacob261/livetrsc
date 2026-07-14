from __future__ import annotations

import re
import time
from dataclasses import dataclass

_WHITESPACE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    return _WHITESPACE.sub(" ", value).strip()


def longest_common_prefix(left: list[str], right: list[str]) -> list[str]:
    length = 0
    for first, second in zip(left, right, strict=False):
        if first != second:
            break
        length += 1
    return left[:length]


@dataclass(frozen=True, slots=True)
class StabilityUpdate:
    revision: int
    text: str
    stable_text: str
    newly_stable_tokens: int


class PartialStabilityTracker:
    """Deterministic, monotonic token-prefix stability tracking."""

    def __init__(self, stability_ms: int = 700) -> None:
        self.stability_seconds = stability_ms / 1000
        self.current_tokens: list[str] = []
        self.previous_tokens: list[str] = []
        self.stable_tokens: list[str] = []
        self.committed_tokens: list[str] = []
        self.revision = 0
        self.last_change_at = time.monotonic()
        self._same_hypothesis_count = 0
        self._finalized = False

    def update(self, hypothesis: str, *, now: float | None = None) -> StabilityUpdate | None:
        normalized = normalize_text(hypothesis)
        tokens = normalized.split() if normalized else []
        if tokens == self.current_tokens:
            current_time = now if now is not None else time.monotonic()
            self._same_hypothesis_count += 1
            if len(self.stable_tokens) < len(tokens) and (
                self._same_hypothesis_count >= 2
                or current_time - self.last_change_at >= self.stability_seconds
            ):
                old_len = len(self.stable_tokens)
                self.stable_tokens = tokens.copy()
                self.revision += 1
                return StabilityUpdate(
                    self.revision,
                    " ".join(tokens),
                    " ".join(self.stable_tokens),
                    len(self.stable_tokens) - old_len,
                )
            return None

        current_time = now if now is not None else time.monotonic()
        self.previous_tokens = self.current_tokens
        self.current_tokens = tokens
        self._same_hypothesis_count = 1
        self.revision += 1
        self.last_change_at = current_time
        common = longest_common_prefix(self.previous_tokens, self.current_tokens)
        old_stable_len = len(self.stable_tokens)
        if self.current_tokens[:old_stable_len] == self.stable_tokens:
            if len(common) > old_stable_len:
                self.stable_tokens = common
        else:
            # Stable output is irrevocable. Ignore a later model revision inside it.
            suffix = self.current_tokens[old_stable_len:]
            self.current_tokens = self.stable_tokens + suffix
        return StabilityUpdate(
            revision=self.revision,
            text=" ".join(self.current_tokens),
            stable_text=" ".join(self.stable_tokens),
            newly_stable_tokens=max(0, len(self.stable_tokens) - old_stable_len),
        )

    def finalize(self, hypothesis: str | None = None) -> str:
        if self._finalized:
            return ""
        if hypothesis is not None:
            self.update(hypothesis)
        self._finalized = True
        final_tokens = self.current_tokens or self.stable_tokens
        uncommitted = final_tokens[len(self.committed_tokens) :]
        self.committed_tokens = final_tokens.copy()
        return " ".join(uncommitted)

    def reset_phrase(self) -> None:
        self.current_tokens.clear()
        self.previous_tokens.clear()
        self.stable_tokens.clear()
        self.committed_tokens.clear()
        self.revision = 0
        self.last_change_at = time.monotonic()
        self._same_hypothesis_count = 0
        self._finalized = False

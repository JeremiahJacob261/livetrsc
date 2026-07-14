from __future__ import annotations

from collections import deque

from ..asr.stability import normalize_text


class TranslationContext:
    def __init__(self, max_sentences: int = 2, max_tokens: int = 256) -> None:
        self.max_sentences = max_sentences
        self.max_tokens = max_tokens
        self._source: deque[str] = deque(maxlen=max_sentences)
        self._translations: deque[str] = deque(maxlen=max_sentences)

    def seed(self, source: str = "", translation: str = "") -> None:
        if source := normalize_text(source):
            self._source.append(source)
        if translation := normalize_text(translation):
            self._translations.append(translation)

    def source_with_current(self, current: str) -> str:
        current = normalize_text(current)
        pieces = [*self._source, current]
        tokens = " ".join(piece for piece in pieces if piece).split()
        return " ".join(tokens[-self.max_tokens :])

    def bounded_source_context(self, current: str) -> tuple[str, ...]:
        current_tokens = normalize_text(current).split()
        budget = max(0, self.max_tokens - len(current_tokens))
        selected: list[str] = []
        for sentence in reversed(self._source):
            tokens = sentence.split()
            if not budget:
                break
            selected.append(" ".join(tokens[-budget:]))
            budget -= min(len(tokens), budget)
        return tuple(reversed(selected))

    def commit(self, source: str, translation: str) -> None:
        if source := normalize_text(source):
            self._source.append(source)
        if translation := normalize_text(translation):
            self._translations.append(translation)

    @property
    def source_sentences(self) -> tuple[str, ...]:
        return tuple(self._source)

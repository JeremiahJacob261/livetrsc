from __future__ import annotations

import pytest

from soro_backend.streaming.queues import OutboundQueue, TranslationJob, TranslationQueue
from soro_backend.translation.context import TranslationContext


def test_translation_context_is_sentence_and_token_bounded() -> None:
    context = TranslationContext(max_sentences=2, max_tokens=6)
    context.commit("one two three", "a")
    context.commit("four five six", "b")
    context.commit("seven eight nine", "c")
    assert context.source_sentences == ("four five six", "seven eight nine")
    combined = context.source_with_current("ten eleven")
    assert len(combined.split()) == 6
    assert combined.endswith("ten eleven")


@pytest.mark.asyncio
async def test_outbound_coalesces_replaceable_partials_and_keeps_finals() -> None:
    queue = OutboundQueue(3)
    assert await queue.put({"type": "asr.partial", "event_id": 1, "text": "a"})
    assert await queue.put({"type": "asr.partial", "event_id": 2, "text": "ab"})
    assert await queue.put({"type": "asr.final", "event_id": 3, "text": "ab"})
    first = await queue.get()
    second = await queue.get()
    assert first and first["event_id"] == 2
    assert second and second["type"] == "asr.final"


@pytest.mark.asyncio
async def test_translation_queue_supersedes_interim_but_preserves_final() -> None:
    queue = TranslationQueue(final_maxsize=2)
    first = TranslationJob("one", "en", "yo", "s1", 1, False)
    latest = TranslationJob("one two", "en", "yo", "s1", 2, False)
    final = TranslationJob("one two.", "en", "yo", "s1", 3, True)
    await queue.put_interim(first)
    await queue.put_interim(latest)
    await queue.put_final(final)
    assert await queue.get() == final
    await queue.close()
    assert await queue.get() is None

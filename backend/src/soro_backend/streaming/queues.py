from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from typing import Any

from ..errors import ErrorCode, SoroError
from ..protocol import IMPORTANT_EVENT_TYPES, REPLACEABLE_EVENT_TYPES


@dataclass(frozen=True, slots=True)
class ASRJob:
    audio: bytes
    segment_id: str
    start_ms: int
    end_ms: int
    received_at: float
    final: bool


class ASRQueue:
    """One replaceable partial plus bounded, lossless phrase-final work."""

    def __init__(self, final_maxsize: int = 4) -> None:
        self._finals: asyncio.Queue[ASRJob] = asyncio.Queue(maxsize=final_maxsize)
        self._latest_partial: ASRJob | None = None
        self._condition = asyncio.Condition()
        self._closed = False

    async def put_partial(self, job: ASRJob) -> None:
        async with self._condition:
            if not self._closed:
                self._latest_partial = job
                self._condition.notify_all()

    async def put_final(self, job: ASRJob) -> None:
        async with self._condition:
            if self._closed:
                raise RuntimeError("ASR queue is closed")
            if self._latest_partial and self._latest_partial.segment_id == job.segment_id:
                self._latest_partial = None
        await self._finals.put(job)
        async with self._condition:
            self._condition.notify_all()

    async def get(self) -> ASRJob | None:
        while True:
            try:
                return self._finals.get_nowait()
            except asyncio.QueueEmpty:
                pass
            async with self._condition:
                if self._latest_partial is not None:
                    job = self._latest_partial
                    self._latest_partial = None
                    return job
                if self._closed and self._finals.empty():
                    return None
                await self._condition.wait()

    async def close(self) -> None:
        async with self._condition:
            self._closed = True
            self._latest_partial = None
            self._condition.notify_all()


class OutboundQueue:
    """Bounded ordered queue with partial coalescing and protected final events."""

    def __init__(self, maxsize: int) -> None:
        self.maxsize = maxsize
        self._items: deque[dict[str, Any]] = deque()
        self._condition = asyncio.Condition()
        self._closed = False

    async def put(self, event: dict[str, Any], *, wait_seconds: float = 1.0) -> bool:
        async with self._condition:
            if self._closed:
                return False
            event_type = str(event.get("type"))
            if event_type in REPLACEABLE_EVENT_TYPES:
                for index in range(len(self._items) - 1, -1, -1):
                    if self._items[index].get("type") == event_type:
                        del self._items[index]
                        break
            if len(self._items) >= self.maxsize:
                if event_type not in IMPORTANT_EVENT_TYPES:
                    return False
                try:
                    await asyncio.wait_for(
                        self._condition.wait_for(lambda: len(self._items) < self.maxsize),
                        wait_seconds,
                    )
                except TimeoutError as exc:
                    raise SoroError(
                        ErrorCode.CLIENT_TOO_SLOW,
                        "The client is not receiving events quickly enough.",
                        close_code=1013,
                        retryable=True,
                    ) from exc
            self._items.append(event)
            self._condition.notify_all()
            return True

    async def get(self) -> dict[str, Any] | None:
        async with self._condition:
            await self._condition.wait_for(lambda: bool(self._items) or self._closed)
            if self._items:
                item = self._items.popleft()
                self._condition.notify_all()
                return item
            return None

    async def close(self) -> None:
        async with self._condition:
            self._closed = True
            self._condition.notify_all()

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True, slots=True)
class TranslationJob:
    text: str
    source_lang: str
    target_lang: str
    segment_id: str
    revision: int
    final: bool
    source_text: str = ""
    received_at: float = 0.0


class TranslationQueue:
    """One latest interim request plus a lossless bounded final queue."""

    def __init__(self, final_maxsize: int) -> None:
        self._finals: asyncio.Queue[TranslationJob] = asyncio.Queue(maxsize=final_maxsize)
        self._latest_interim: TranslationJob | None = None
        self._condition = asyncio.Condition()
        self._closed = False

    async def put_interim(self, job: TranslationJob) -> None:
        async with self._condition:
            if not self._closed:
                self._latest_interim = job
                self._condition.notify_all()

    async def put_final(self, job: TranslationJob) -> None:
        if self._closed:
            raise RuntimeError("translation queue is closed")
        async with self._condition:
            if self._latest_interim and self._latest_interim.segment_id == job.segment_id:
                self._latest_interim = None
        await self._finals.put(job)
        async with self._condition:
            self._condition.notify_all()

    async def get(self) -> TranslationJob | None:
        while True:
            try:
                return self._finals.get_nowait()
            except asyncio.QueueEmpty:
                pass
            async with self._condition:
                if self._latest_interim is not None:
                    job = self._latest_interim
                    self._latest_interim = None
                    return job
                if self._closed and self._finals.empty():
                    return None
                await self._condition.wait()

    async def close(self) -> None:
        async with self._condition:
            self._closed = True
            self._latest_interim = None
            self._condition.notify_all()

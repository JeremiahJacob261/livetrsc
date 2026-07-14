from __future__ import annotations

import asyncio
from typing import Any


class EventSequencer:
    def __init__(self, last_event_id: int = 0) -> None:
        self._event_id = last_event_id
        self._lock = asyncio.Lock()

    async def assign(self, event: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            self._event_id += 1
            return {**event, "event_id": self._event_id}

    @property
    def current(self) -> int:
        return self._event_id

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from typing import TypeVar

T = TypeVar("T")


class InferenceScheduler:
    """Bounded worker pool; asyncio never executes blocking GPU calls itself."""

    def __init__(self, max_workers: int = 3) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="soro-gpu")
        self.asr_locks = {"en": asyncio.Lock(), "yo": asyncio.Lock()}
        self.translation_lock = asyncio.Lock()

    async def call(
        self,
        lock: asyncio.Lock,
        function: Callable[[], T],
        *,
        timeout_seconds: float,
    ) -> tuple[T, float]:
        queued_at = perf_counter()
        async with lock:
            queue_ms = (perf_counter() - queued_at) * 1000
            loop = asyncio.get_running_loop()
            future = loop.run_in_executor(self._executor, function)
            try:
                result = await asyncio.wait_for(asyncio.shield(future), timeout_seconds)
            except asyncio.CancelledError:
                # GPU kernels cannot be safely interrupted. Await the bounded worker so
                # a disconnected session never leaves an untracked inference call.
                await asyncio.shield(future)
                raise
            except TimeoutError:
                await asyncio.shield(future)
                raise
            return result, queue_ms

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=False)

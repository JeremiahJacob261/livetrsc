from __future__ import annotations

from collections import deque


class ByteRingBuffer:
    """A byte-capacity rolling buffer that trims oldest samples exactly."""

    def __init__(self, capacity_bytes: int) -> None:
        if capacity_bytes <= 0:
            raise ValueError("capacity_bytes must be positive")
        self.capacity_bytes = capacity_bytes
        self._chunks: deque[bytes] = deque()
        self._size = 0

    def append(self, data: bytes) -> None:
        if not data:
            return
        if len(data) >= self.capacity_bytes:
            self._chunks.clear()
            self._chunks.append(data[-self.capacity_bytes :])
            self._size = self.capacity_bytes
            return
        self._chunks.append(data)
        self._size += len(data)
        overflow = self._size - self.capacity_bytes
        while overflow > 0:
            first = self._chunks[0]
            if len(first) <= overflow:
                self._chunks.popleft()
                self._size -= len(first)
                overflow -= len(first)
            else:
                self._chunks[0] = first[overflow:]
                self._size -= overflow
                overflow = 0

    def clear(self) -> None:
        self._chunks.clear()
        self._size = 0

    def bytes(self) -> bytes:
        return b"".join(self._chunks)

    def __len__(self) -> int:
        return self._size

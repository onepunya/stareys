"""Short-lived cache for queries repeated on every send."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

TTL = 300.0
MAX_ENTRIES = 500


class QueryCache:
    def __init__(self) -> None:
        self._store: dict[Any, tuple[float, Any]] = {}
        self._generation = 0

    def clear(self) -> None:
        self._store.clear()
        self._generation += 1

    async def get(self, key: Any, fetch: Callable[[], Awaitable[Any]]) -> Any:
        hit = self._store.get(key)
        if hit and time.monotonic() - hit[0] < TTL:
            return hit[1]
        generation = self._generation
        value = await fetch()
        # a change notified while fetching must not be overwritten by old data
        if generation == self._generation:
            if len(self._store) >= MAX_ENTRIES:
                self._store.clear()
            self._store[key] = (time.monotonic(), value)
        return value

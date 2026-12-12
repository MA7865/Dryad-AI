"""A small in-memory cache with two lifetimes, used by the live fire endpoint.

Why: every browser tab that shows the live map would otherwise send its own request to NASA FIRMS, which limits
each key to 5,000 requests per 10 minutes. With this cache the backend asks NASA at most once per
`fresh_seconds` for the same query, whatever the number of viewers.

  fresh: young enough to serve without asking NASA again.
  stale: old, but better than nothing if NASA cannot be reached (the caller must label it stale).

The cache lives in the memory of one server process and is empty after a restart. That is fine here.
"""
import copy
import threading
import time
from typing import Any, Callable, Hashable, Optional


class TTLCache:
    def __init__(self, fresh_seconds: float, stale_seconds: float,
                 clock: Callable[[], float] = time.monotonic, max_entries: int = 32):
        if stale_seconds < fresh_seconds:
            raise ValueError("stale_seconds must not be shorter than fresh_seconds")
        self.fresh_seconds, self.stale_seconds, self.max_entries = fresh_seconds, stale_seconds, max_entries
        self._clock = clock
        self._items: dict = {}
        self._lock = threading.Lock()

    def _get(self, key: Hashable, max_age: float) -> Optional[Any]:
        with self._lock:
            hit = self._items.get(key)
            if hit is None:
                return None
            stored_at, value = hit
            if self._clock() - stored_at > max_age:
                return None
            return copy.deepcopy(value)       # callers may change what they get without touching the cache

    def get_fresh(self, key: Hashable) -> Optional[Any]:
        return self._get(key, self.fresh_seconds)

    def get_stale(self, key: Hashable) -> Optional[Any]:
        """Anything stored within stale_seconds, including entries that are no longer fresh."""
        return self._get(key, self.stale_seconds)

    def put(self, key: Hashable, value: Any) -> None:
        with self._lock:
            self._items[key] = (self._clock(), copy.deepcopy(value))
            while len(self._items) > self.max_entries:            # drop the oldest
                oldest = min(self._items, key=lambda k: self._items[k][0])
                del self._items[oldest]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

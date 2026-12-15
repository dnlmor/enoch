"""Per-user rate limits for the expensive endpoints, kept in memory.

A sliding window: a user may make `limit` requests in any `window_seconds`. Limits are
per process and reset on restart, which is enough for one local or single-instance
server. Several instances (Version 1.5+) need a shared store or limits at the proxy.
"""

import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowLimiter:
    def __init__(
        self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def hit(self, key: str) -> float | None:
        """Records a request. Returns None if allowed, else seconds until one is allowed."""
        now = self._clock()
        with self._lock:
            self._calls += 1
            if self._calls % 1000 == 0:
                self._forget_idle(now)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(0.0, hits[0] + self.window_seconds - now)
            hits.append(now)
            return None

    def _forget_idle(self, now: float) -> None:
        """Forgets users with no recent requests, so memory stays bounded."""
        idle = [k for k, h in self._hits.items() if not h or h[-1] <= now - self.window_seconds]
        for key in idle:
            del self._hits[key]

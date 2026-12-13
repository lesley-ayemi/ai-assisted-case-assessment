"""A small in-memory rate limit for the public form. Resets on restart and is per process,
which suits a single-instance service; use a shared store if the API is ever scaled out."""

import time
from collections import deque
from threading import Lock

WINDOW_SECONDS = 3600


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = Lock()
        self._hits: deque[tuple[float, str]] = deque()

    def allow(self, visitor: str, per_visitor: int, overall: int) -> bool:
        """Record a hit and return True, unless the visitor or the form as a whole is over its limit."""
        with self._lock:
            now = self._clock()
            while self._hits and self._hits[0][0] <= now - WINDOW_SECONDS:
                self._hits.popleft()
            if len(self._hits) >= overall or sum(v == visitor for _, v in self._hits) >= per_visitor:
                return False
            self._hits.append((now, visitor))
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

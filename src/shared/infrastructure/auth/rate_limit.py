import math
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowRateLimiter:
    def __init__(
        self, *, limit: int, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window_s = window_s
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def retry_after(self, key: str) -> int | None:
        now = self._clock()
        return self._wait(self._recent(key, now), now)

    def hit(self, key: str) -> int | None:
        now = self._clock()
        hits = self._recent(key, now)
        wait = self._wait(hits, now)
        if wait is None:
            hits.append(now)
            self._hits[key] = hits
        return wait

    def _wait(self, hits: deque[float], now: float) -> int | None:
        if len(hits) >= self._limit:
            return max(1, math.ceil(hits[0] + self._window_s - now))
        return None

    def _recent(self, key: str, now: float) -> deque[float]:
        hits = self._hits.get(key, deque())
        while hits and now - hits[0] >= self._window_s:
            hits.popleft()
        if not hits:
            self._hits.pop(key, None)
        return hits

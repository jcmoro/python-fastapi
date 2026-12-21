import math
import time
from collections.abc import Callable


class FixedWindowRateLimiter:
    def __init__(
        self, *, limit: int, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = limit
        self._window_s = window_s
        self._clock = clock
        self._windows: dict[str, tuple[float, int]] = {}

    def hit(self, key: str) -> int | None:
        now = self._clock()
        start, used = self._windows.get(key, (now, 0))
        if now - start >= self._window_s:
            start, used = now, 0
        if used >= self._limit:
            return max(1, math.ceil(start + self._window_s - now))
        self._windows[key] = (start, used + 1)
        return None

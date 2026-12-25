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

    def retry_after(self, key: str) -> int | None:
        start, used = self._window(key, self._clock())
        if used >= self._limit:
            return max(1, math.ceil(start + self._window_s - self._clock()))
        return None

    def hit(self, key: str) -> int | None:
        wait = self.retry_after(key)
        if wait is not None:
            return wait
        start, used = self._window(key, self._clock())
        self._windows[key] = (start, used + 1)
        return None

    def _window(self, key: str, now: float) -> tuple[float, int]:
        start, used = self._windows.get(key, (now, 0))
        if now - start >= self._window_s:
            return now, 0
        return start, used

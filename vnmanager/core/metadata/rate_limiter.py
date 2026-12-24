from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Optional

# VNDB API 限制：每 5 分钟 200 次请求
VNDB_MAX_REQUESTS_PER_WINDOW = 200
VNDB_WINDOW_SECONDS = 300.0


class SlidingWindowRateLimiter:
    """线程安全的滑动窗口限速器，按实际请求次数控制速率。"""

    def __init__(
        self,
        max_requests: int = VNDB_MAX_REQUESTS_PER_WINDOW,
        window_seconds: float = VNDB_WINDOW_SECONDS,
        *,
        monotonic_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(0.0, float(window_seconds))
        self._monotonic = monotonic_fn or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self._lock = threading.Lock()
        self._timestamps: deque[float] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()

    def acquire(self, cancel_event: Optional[threading.Event] = None) -> bool:
        """占用一个请求配额；超额时等待窗口释放。期间取消返回 False。"""
        while True:
            if cancel_event is not None and cancel_event.is_set():
                return False
            with self._lock:
                now = self._monotonic()
                self._prune(now)
                if len(self._timestamps) < self.max_requests:
                    self._timestamps.append(now)
                    return True
                wait_for = (self._timestamps[0] + self.window_seconds) - now

            remaining = max(0.0, wait_for)
            step = 0.05
            while remaining > 0.0:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                chunk = min(step, remaining)
                self._sleep(chunk)
                remaining -= chunk


_default_vndb_limiter = SlidingWindowRateLimiter()


def get_vndb_rate_limiter() -> SlidingWindowRateLimiter:
    """获取进程内共享的 VNDB 请求限速器。"""
    return _default_vndb_limiter

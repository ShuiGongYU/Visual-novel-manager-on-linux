import logging
import threading
from typing import Callable

logger = logging.getLogger(__name__)


class Event:
    """线程安全的轻量事件，替代 core 层中的 Qt Signal。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._subscribers: list[Callable] = []

    def subscribe(self, callback: Callable) -> None:
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def emit(self, *args, **kwargs) -> None:
        with self._lock:
            callbacks = list(self._subscribers)
        for callback in callbacks:
            try:
                callback(*args, **kwargs)
            except Exception:
                logger.exception("事件回调执行异常: %r", callback)

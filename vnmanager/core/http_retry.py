from __future__ import annotations

import logging
import time
from typing import Any, Callable

import requests

logger = logging.getLogger(__name__)

_RETRY_DELAYS_SECONDS = (0.5, 1.5)


def call_with_retry(
    send: Callable[[], Any],
    *,
    retry_on: tuple[type[Exception], ...] = (requests.ConnectionError, requests.Timeout),
) -> Any:
    """连接中断或超时后重试，仅用于重复发送无副作用的请求。"""
    for delay in _RETRY_DELAYS_SECONDS:
        try:
            return send()
        except retry_on as exc:
            logger.info("请求中断，%.1f 秒后重试: %s", delay, type(exc).__name__)
            time.sleep(delay)
    return send()

from __future__ import annotations

import atexit
import logging
import threading
from typing import Callable, Optional

from PySide6.QtCore import QtMsgType, qInstallMessageHandler

_installed = False
_atexit_registered = False
_previous_handler: Optional[Callable] = None
_state = threading.local()

_LEVEL_MAP = {
    QtMsgType.QtDebugMsg: logging.DEBUG,
    QtMsgType.QtInfoMsg: logging.INFO,
    QtMsgType.QtWarningMsg: logging.WARNING,
    QtMsgType.QtCriticalMsg: logging.ERROR,
    QtMsgType.QtFatalMsg: logging.CRITICAL,
}


def _qt_message_handler(msg_type: QtMsgType, context, message: str) -> None:
    if getattr(_state, "active", False):
        return
    _state.active = True
    try:
        level = _LEVEL_MAP.get(msg_type, logging.INFO)
        category = getattr(context, "category", None) if context is not None else None
        if category and category != "default":
            logger_name = f"qt.{category}"
        else:
            logger_name = "qt"
        logging.getLogger(logger_name).log(level, "%s", message)
    except Exception:
        pass
    finally:
        _state.active = False


def install_qt_message_handler() -> None:
    """幂等安装 Qt 消息处理器，并在进程退出时自动卸载。"""
    global _installed, _atexit_registered, _previous_handler
    if _installed:
        return
    _previous_handler = qInstallMessageHandler(_qt_message_handler)
    _installed = True
    if not _atexit_registered:
        atexit.register(uninstall_qt_message_handler)
        _atexit_registered = True


def uninstall_qt_message_handler() -> None:
    """幂等卸载 Qt 消息处理器并恢复原处理器。"""
    global _installed, _previous_handler
    if not _installed:
        return
    prev = _previous_handler
    _previous_handler = None
    _installed = False
    try:
        qInstallMessageHandler(prev)
    except Exception:
        pass

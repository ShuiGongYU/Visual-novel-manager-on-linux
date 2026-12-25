from __future__ import annotations

import logging

from PySide6.QtCore import qCritical, qDebug, qInfo, qWarning

from services import qt_logging


def test_qt_message_handler_routes_levels_and_is_idempotent(caplog):
    try:
        qt_logging.install_qt_message_handler()
        qt_logging.install_qt_message_handler()

        with caplog.at_level(logging.DEBUG, logger="qt"):
            qDebug("qt-debug-msg")
            qInfo("qt-info-msg")
            qWarning("qt-warning-msg")
            qCritical("qt-critical-msg")

        records = {r.getMessage(): (r.name, r.levelno) for r in caplog.records}
        assert records["qt-debug-msg"] == ("qt", logging.DEBUG)
        assert records["qt-info-msg"] == ("qt", logging.INFO)
        assert records["qt-warning-msg"] == ("qt", logging.WARNING)
        assert records["qt-critical-msg"] == ("qt", logging.ERROR)

        caplog.clear()
        qt_logging.uninstall_qt_message_handler()
        qt_logging.uninstall_qt_message_handler()
        with caplog.at_level(logging.DEBUG, logger="qt"):
            qWarning("after-uninstall")
        assert caplog.records == []
    finally:
        qt_logging.uninstall_qt_message_handler()


def test_qt_message_handler_swallows_exceptions_and_guards_reentrancy():
    from unittest.mock import patch

    seen = []

    def _reentrant_get_logger(name=None):
        seen.append(name)
        if len(seen) == 1:
            # 触发重入，应被守卫忽略
            qWarning("reentrant-msg")
            raise RuntimeError("boom")
        return logging.Logger("noop")

    try:
        qt_logging.install_qt_message_handler()
        with patch.object(qt_logging.logging, "getLogger", side_effect=_reentrant_get_logger):
            qWarning("should-not-throw")
        assert seen == ["qt"]
    finally:
        qt_logging.uninstall_qt_message_handler()

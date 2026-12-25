from __future__ import annotations

import atexit
import faulthandler
import logging
from pathlib import Path
import sys
import threading
from typing import IO, Optional

from core import config
from core.log_redaction import RedactingFormatter
from core.log_store import APP_KEEP_SESSIONS, SegmentedLogWriter, prune_sessions
from core.settings_manager import SettingsManager

LOG_FORMAT = "%(asctime)s.%(msecs)03d [%(levelname)s] pid=%(process)d %(threadName)s %(name)s:%(lineno)d - %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
GAME_OUTPUT_LOGGER_NAME = "game.output"
_NOISY_LOGGERS = ("urllib3", "googleapiclient", "google", "google_auth_httplib2")

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_initialized = False
_atexit_registered = False
_current_level = logging.INFO
_console_handler: Optional[logging.StreamHandler] = None
_file_handler: Optional[_SegmentedLogHandler] = None
_writer: Optional[SegmentedLogWriter] = None
_crash_file: Optional[IO[str]] = None


class _ExcludeLoggerFilter(logging.Filter):
    """排除指定 logger 及其子 logger 的记录。"""

    def __init__(self, excluded_name: str) -> None:
        super().__init__()
        self._excluded = excluded_name
        self._prefix = f"{excluded_name}."

    def filter(self, record: logging.LogRecord) -> bool:
        return record.name != self._excluded and not record.name.startswith(self._prefix)


class _SegmentedLogHandler(logging.Handler):
    """将日志记录写入 SegmentedLogWriter。"""

    def __init__(self, writer: SegmentedLogWriter) -> None:
        super().__init__()
        self.writer = writer

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.writer.write_line(self.format(record))
        except Exception:
            self.handleError(record)

    def flush(self) -> None:
        self.writer.flush()

    def close(self) -> None:
        self.writer.close()
        super().close()


def _parse_level(level) -> int:
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        return getattr(logging, level.upper(), logging.INFO)
    return logging.INFO


def _build_formatter() -> RedactingFormatter:
    return RedactingFormatter(LOG_FORMAT, DATE_FORMAT)


def _apply_noisy_logger_levels() -> None:
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def _remove_owned_handler(handler: Optional[logging.Handler]) -> None:
    if handler is None:
        return
    logging.root.removeHandler(handler)
    handler.close()


def _flush_owned_handlers() -> None:
    for handler in (_file_handler, _console_handler):
        if handler is None:
            continue
        try:
            handler.flush()
        except (OSError, ValueError):
            # 终端可能已关闭
            pass


def _remove_legacy_log_file() -> None:
    try:
        (config.DATA_DIR / "timetracker_test.log").unlink(missing_ok=True)
    except OSError:
        pass


def _enable_file_logging_locked() -> None:
    global _file_handler, _writer, _crash_file
    if _file_handler is not None:
        return

    _remove_legacy_log_file()
    try:
        writer = SegmentedLogWriter(config.APP_LOGS_DIR)
    except OSError as exc:
        logger.warning("日志目录不可写，仅保留终端输出: %s", exc)
        return

    handler = _SegmentedLogHandler(writer)
    handler.setLevel(_current_level)
    handler.setFormatter(_build_formatter())
    handler.addFilter(_ExcludeLoggerFilter(GAME_OUTPUT_LOGGER_NAME))
    logging.root.addHandler(handler)

    _writer = writer
    _file_handler = handler
    prune_sessions(config.APP_LOGS_DIR, APP_KEEP_SESSIONS)

    try:
        _crash_file = open(writer.crash_path, "w", encoding="utf-8")
    except OSError as exc:
        logger.warning("无法创建崩溃记录文件: %s", exc)
        return
    faulthandler.enable(file=_crash_file, all_threads=True)


def _disable_file_logging_locked() -> None:
    global _file_handler, _writer, _crash_file

    if _crash_file is not None:
        faulthandler.disable()
        crash_path = Path(_crash_file.name)
        try:
            _crash_file.close()
            if crash_path.stat().st_size == 0:
                crash_path.unlink()
        except OSError:
            pass
        _crash_file = None

    handler = _file_handler
    _file_handler = None
    _writer = None
    _remove_owned_handler(handler)


def setup_logging(level="INFO") -> None:
    """初始化日志系统；重复调用等同于 set_log_level，不清空外部 handler。"""
    global _initialized, _atexit_registered, _current_level, _console_handler
    with _lock:
        if _initialized:
            set_log_level(level)
            return

        _current_level = _parse_level(level)
        logging.root.setLevel(_current_level)

        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(_current_level)
        console_handler.setFormatter(_build_formatter())
        logging.root.addHandler(console_handler)
        _console_handler = console_handler

        _apply_noisy_logger_levels()

        user_settings = SettingsManager()
        write_to_file = bool(user_settings.get(config.USER_CONF_LOG_TO_FILE, True))
        if write_to_file:
            _enable_file_logging_locked()

        sys.excepthook = handle_exception
        threading.excepthook = handle_thread_exception

        if not _atexit_registered:
            # 最先注册、最后执行，其他退出回调的日志仍能写入
            atexit.register(shutdown_logging)
            _atexit_registered = True

        _initialized = True
        logger.debug("Initialized at log level %s", logging.getLevelName(_current_level))


def set_log_level(level) -> None:
    """运行中切换日志级别，保留已有日志。"""
    global _current_level
    with _lock:
        _current_level = _parse_level(level)
        logging.root.setLevel(_current_level)
        if _console_handler is not None:
            _console_handler.setLevel(_current_level)
        if _file_handler is not None:
            _file_handler.setLevel(_current_level)
        _apply_noisy_logger_levels()


def set_file_logging(enabled: bool) -> None:
    """运行中开关文件日志；重新开启时新建会话文件。"""
    with _lock:
        if enabled:
            _enable_file_logging_locked()
        else:
            _disable_file_logging_locked()


def current_log_file() -> Optional[Path]:
    """返回当前应用日志文件路径，未开启文件日志时返回 None。"""
    with _lock:
        return _writer.path if _writer is not None else None


def shutdown_logging() -> None:
    """幂等关闭本模块管理的日志资源。"""
    global _initialized, _console_handler
    with _lock:
        _disable_file_logging_locked()
        console_handler = _console_handler
        _console_handler = None
        _remove_owned_handler(console_handler)
        _initialized = False


def handle_exception(exc_type, exc_value, exc_traceback) -> None:
    """记录未捕获异常并立即刷新缓冲，不关闭日志处理器。"""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    logger.critical("Uncaught exception:", exc_info=(exc_type, exc_value, exc_traceback))
    _flush_owned_handlers()


def handle_thread_exception(args) -> None:
    """记录子线程未捕获异常并刷新缓冲。"""
    thread_name = args.thread.name if getattr(args, "thread", None) is not None else "unknown"
    logger.critical(
        "Uncaught thread exception in %s:",
        thread_name,
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )
    _flush_owned_handlers()

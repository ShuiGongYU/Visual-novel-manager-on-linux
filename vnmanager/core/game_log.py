from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import BinaryIO, Iterator, Optional, Sequence

from core import config
from core.game_manager import GameManager
from core.log_redaction import format_command, redact_text
from core.log_store import (
    GAME_KEEP_SESSIONS,
    GAME_TOTAL_MAX_BYTES,
    SEGMENT_MAX_BYTES,
    LogSession,
    SegmentedLogWriter,
    is_session_locked,
    list_sessions,
    prune_sessions,
    prune_total,
)
from core.screenshot_storage import is_path_within_dir, safe_game_dir_name
from core.system_utils import SystemUtils

logger = logging.getLogger(__name__)

_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
_FOOTER_READ_BYTES = 2048
_FOOTER_RE = re.compile(
    r"^# finished_at: .+? \| exit_code: (None|-?\d+) \| duration: (\d+(?:\.\d+)?)s$"
)


def game_log_dir(game_name: str) -> Path:
    """返回指定游戏在 GAME_LOGS_DIR 下的日志目录。"""
    return config.GAME_LOGS_DIR / safe_game_dir_name(game_name)


def _safe_game_log_dir(game_name: str) -> Optional[Path]:
    if not game_name:
        return None
    target = game_log_dir(game_name)
    if not is_path_within_dir(target, config.GAME_LOGS_DIR):
        return None
    return target


def _parse_footer(path: Path) -> tuple[Optional[int], Optional[float]]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - _FOOTER_READ_BYTES))
            tail = fh.read()
    except OSError:
        return None, None

    text = tail.decode("utf-8", errors="replace")
    for line in reversed(text.splitlines()):
        match = _FOOTER_RE.match(line.strip())
        if match:
            raw_code, raw_duration = match.groups()
            exit_code = None if raw_code == "None" else int(raw_code)
            return exit_code, float(raw_duration)
    return None, None


@dataclass(frozen=True)
class GameRun:
    """单次游戏运行日志摘要。"""

    session: LogSession
    started_at: datetime
    exit_code: Optional[int]
    duration_seconds: Optional[float]
    running: bool


class GameLogRecorder:
    """记录单次游戏运行的控制台输出及起止元数据。"""

    def __init__(
        self,
        game_name: str,
        *,
        prefix: str = "",
        runner: str = "",
        command: Sequence[str] = (),
        max_bytes: int = SEGMENT_MAX_BYTES,
        keep_sessions: int = GAME_KEEP_SESSIONS,
        total_max_bytes: int = GAME_TOTAL_MAX_BYTES,
    ) -> None:
        directory = game_log_dir(game_name)
        self._writer = SegmentedLogWriter(directory, max_bytes=max_bytes)
        self._lock = threading.Lock()
        self._finished = False
        self._started_monotonic = time.monotonic()

        header = {
            "game": game_name,
            "version": config.VERSION,
            "started_at": datetime.now().strftime(_TIME_FORMAT),
            "prefix": prefix,
            "runner": runner,
            "command": format_command(command),
        }
        for key, value in header.items():
            self.write_line(f"# {key}: {value}")

        prune_sessions(directory, keep_sessions)
        prune_total(config.GAME_LOGS_DIR, total_max_bytes)

    @property
    def path(self) -> Path:
        return self._writer.path

    def write_line(self, text: str) -> bool:
        """写入一行，已结束时返回 False。"""
        line = redact_text(text)
        with self._lock:
            if self._finished:
                return False
            self._writer.write_line(line)
            return True

    def finish(self, exit_code: Optional[int] = None) -> None:
        with self._lock:
            if self._finished:
                return
            self._finished = True
            duration = max(0.0, time.monotonic() - self._started_monotonic)
            finished_at = datetime.now().strftime(_TIME_FORMAT)
            self._writer.write_line(
                f"# finished_at: {finished_at} | exit_code: {exit_code} | duration: {duration:.1f}s"
            )
            self._writer.close()


def list_game_runs(game_name: str) -> list[GameRun]:
    """列出指定游戏的全部运行记录，最新的在前。"""
    sessions = list_sessions(game_log_dir(game_name))
    runs: list[GameRun] = []
    for session in sessions:
        running = is_session_locked(session)
        exit_code: Optional[int] = None
        duration: Optional[float] = None
        if not running and session.segments:
            exit_code, duration = _parse_footer(session.segments[-1])
        runs.append(
            GameRun(
                session=session,
                started_at=session.started_at,
                exit_code=exit_code,
                duration_seconds=duration,
                running=running,
            )
        )
    return runs


def _decode_line(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").rstrip("\r")


def iter_run_lines(run: GameRun) -> Iterator[str]:
    """按时间顺序逐行读取该次运行各分段日志。"""
    for segment in run.session.segments:
        try:
            with open(segment, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    yield line.rstrip("\r\n")
        except OSError:
            continue


class LogTail:
    """增量读取日志新增的完整行，跨轮转时不丢旧段末尾。"""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._file: Optional[BinaryIO] = None
        self._buffer = b""

    def _is_replaced(self) -> bool:
        try:
            return not os.path.samestat(os.fstat(self._file.fileno()), os.stat(self._path))
        except OSError:
            return True

    def _read_lines(self) -> list[str]:
        try:
            self._buffer += self._file.read()
        except OSError:
            return []
        *complete, self._buffer = self._buffer.split(b"\n")
        return [_decode_line(part) for part in complete]

    def read_new(self) -> list[str]:
        """返回自上次读取以来新增的完整行。"""
        lines: list[str] = []
        if self._file is not None and self._is_replaced():
            lines = self._read_lines()
            if self._buffer:
                lines.append(_decode_line(self._buffer))
            self.close()
        if self._file is None:
            try:
                self._file = open(self._path, "rb")
            except OSError:
                return lines
        return lines + self._read_lines()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
        self._buffer = b""

    def is_reading(self, fh: BinaryIO) -> bool:
        """判断 fh 是否就是当前正在跟读的文件。"""
        return self._file is not None and os.path.samestat(
            os.fstat(self._file.fileno()), os.fstat(fh.fileno())
        )


def follow_run(run: GameRun) -> tuple[list[str], LogTail]:
    """读取运行中日志的旧段与当前段并接上 LogTail，跨轮转不重不漏。"""
    directory = run.session.segments[0].parent
    tail = LogTail(directory / f"{run.session.stem}.log")
    # 先固定当前段再读旧段，期间发生轮转时旧段就是已打开的文件，跳过以免重复
    current = tail.read_new()
    previous: list[str] = []
    try:
        with open(directory / f"{run.session.stem}.1.log", "rb") as fh:
            if not tail.is_reading(fh):
                previous = [_decode_line(raw.rstrip(b"\n")) for raw in fh]
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning("读取旧日志分段失败 '%s': %s", run.session.stem, exc)
    return previous + current, tail


def migrate_game_logs(old_name: str, new_name: str) -> None:
    """游戏改名时迁移日志目录，目标已有的同名文件不覆盖。"""
    old_dir = _safe_game_log_dir(old_name)
    new_dir = _safe_game_log_dir(new_name)
    if old_dir is None or new_dir is None or old_dir == new_dir or not old_dir.is_dir():
        return
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("创建游戏日志目录失败 '%s': %s", new_dir, exc)
        return
    if not SystemUtils.move_directory_contents(old_dir, new_dir):
        return
    try:
        old_dir.rmdir()
    except OSError as exc:
        logger.warning("旧游戏日志目录未清空 '%s': %s", old_dir, exc)


def delete_game_logs(game_name: str) -> None:
    """删除指定游戏的日志目录，仅操作 GAME_LOGS_DIR 之内的路径。"""
    target = _safe_game_log_dir(game_name)
    if target is None or not target.is_dir():
        return
    try:
        shutil.rmtree(target)
    except OSError as exc:
        logger.warning("删除游戏日志目录失败 '%s': %s", target, exc)


GameManager.game_renamed.subscribe(migrate_game_logs)
GameManager.game_deleted.subscribe(delete_game_logs)

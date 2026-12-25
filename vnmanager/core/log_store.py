from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import errno
import fcntl
import os
from pathlib import Path
import re
import threading
from typing import Optional

SEGMENT_MAX_BYTES = 5 * 1024 * 1024
APP_KEEP_SESSIONS = 10
GAME_KEEP_SESSIONS = 5
GAME_TOTAL_MAX_BYTES = 200 * 1024 * 1024

_LOG_FILE_RE = re.compile(r"^(\d{8}-\d{6})-(\d+)(?:-(\d+))?(?:\.(1))?\.(log|crash)$")


@dataclass(frozen=True)
class LogSession:
    """单次运行的日志会话元数据。"""

    stem: str
    started_at: datetime
    segments: tuple[Path, ...]
    crash_path: Optional[Path]
    # 被信号终止的会话会残留空的 .crash，不算崩溃
    crashed: bool
    size: int


def _parse_session_file(path: Path) -> Optional[tuple[str, datetime, str, bool]]:
    match = _LOG_FILE_RE.match(path.name)
    if not match:
        return None
    ts_str, pid_str, seq_str, seg_str, ext = match.groups()
    if ext == "crash" and seg_str is not None:
        return None
    try:
        started_at = datetime.strptime(ts_str, "%Y%m%d-%H%M%S")
    except ValueError:
        return None
    stem = f"{ts_str}-{pid_str}" + (f"-{seq_str}" if seq_str else "")
    is_prev_segment = seg_str == "1"
    return stem, started_at, ext, is_prev_segment


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _is_file_locked(path: Path) -> bool:
    """通过非阻塞 flock 探测文件是否仍被某进程持有锁（兼容 Flatpak 独立 PID 命名空间）。"""
    fd: Optional[int] = None
    try:
        fd = os.open(path, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except FileNotFoundError:
        return False
    except OSError as exc:
        if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            return True
        return False
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def is_session_locked(session: LogSession) -> bool:
    """探测会话是否仍有任意分段文件被进程持有 flock 锁。"""
    return any(_is_file_locked(path) for path in session.segments)


def _lock_fd(fd: int) -> None:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
    except OSError:
        # 部分网络文件系统不支持 flock，此时仍允许写日志
        pass


def _delete_session(session: LogSession) -> list[Path]:
    removed: list[Path] = []
    targets = list(session.segments)
    if session.crash_path is not None:
        targets.append(session.crash_path)
    for path in targets:
        try:
            path.unlink()
            removed.append(path)
        except OSError:
            pass
    return removed


def list_sessions(directory: Path | str) -> list[LogSession]:
    """列出目录下所有符合命名规则的日志会话，最新的在前。"""
    target = Path(directory)
    if not target.is_dir():
        return []

    grouped: dict[str, dict] = {}
    try:
        entries = list(target.iterdir())
    except OSError:
        return []

    for entry in entries:
        try:
            if not entry.is_file():
                continue
        except OSError:
            continue
        parsed = _parse_session_file(entry)
        if parsed is None:
            continue
        stem, started_at, ext, is_prev = parsed
        info = grouped.setdefault(
            stem,
            {
                "started_at": started_at,
                "prev": None,
                "curr": None,
                "crash": None,
            },
        )
        if ext == "crash":
            info["crash"] = entry
        elif is_prev:
            info["prev"] = entry
        else:
            info["curr"] = entry

    sessions: list[LogSession] = []
    for stem, info in grouped.items():
        segments = tuple(p for p in (info["prev"], info["curr"]) if p is not None)
        crash_path = info["crash"]
        if not segments and crash_path is None:
            continue
        crash_size = _file_size(crash_path) if crash_path is not None else 0
        sessions.append(
            LogSession(
                stem=stem,
                started_at=info["started_at"],
                segments=segments,
                crash_path=crash_path,
                crashed=crash_size > 0,
                size=sum(_file_size(path) for path in segments) + crash_size,
            )
        )

    sessions.sort(key=lambda s: (s.started_at, s.stem), reverse=True)
    return sessions


def prune_sessions(directory: Path | str, keep: int) -> list[Path]:
    """只保留最近 keep 个会话，跳过仍被锁定的会话。"""
    keep_count = max(0, int(keep))
    sessions = list_sessions(directory)
    removed: list[Path] = []
    for session in sessions[keep_count:]:
        if is_session_locked(session):
            continue
        removed.extend(_delete_session(session))
    return removed


def prune_total(root: Path | str, max_bytes: int) -> list[Path]:
    """按时间从旧到新清理 root 下各子目录的会话，直到总量不超限。"""
    root_path = Path(root)
    if not root_path.is_dir():
        return []

    subdirs: list[Path] = []
    try:
        for entry in root_path.iterdir():
            if entry.is_dir():
                subdirs.append(entry)
    except OSError:
        return []

    all_sessions: list[LogSession] = []
    for subdir in subdirs:
        all_sessions.extend(list_sessions(subdir))

    total_size = sum(s.size for s in all_sessions)
    removed: list[Path] = []
    if total_size > max_bytes:
        all_sessions.sort(key=lambda s: (s.started_at, s.stem))
        for session in all_sessions:
            if total_size <= max_bytes:
                break
            if is_session_locked(session):
                continue
            deleted = _delete_session(session)
            if deleted:
                removed.extend(deleted)
                total_size -= session.size

    for subdir in subdirs:
        try:
            if not any(subdir.iterdir()):
                subdir.rmdir()
        except OSError:
            pass

    return removed


class SegmentedLogWriter:
    """单进程独占、线程安全、带 flock 锁和双段上限的日志文件写入器。"""

    def __init__(self, directory: Path | str, max_bytes: int = SEGMENT_MAX_BYTES) -> None:
        self._dir = Path(directory)
        self._max_bytes = max(1, int(max_bytes))
        self._lock = threading.RLock()
        self._fd: Optional[int] = None
        self._size = 0
        self._closed = False

        self._dir.mkdir(parents=True, exist_ok=True)
        self._stem, self._path, self._fd = self._create_exclusive_file()
        self._prev_path = self._dir / f"{self._stem}.1.log"
        self._crash_path = self._dir / f"{self._stem}.crash"

    def _create_exclusive_file(self) -> tuple[str, Path, int]:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        pid = os.getpid()
        base = f"{ts}-{pid}"
        index = 1
        while True:
            stem = base if index == 1 else f"{base}-{index}"
            candidate = self._dir / f"{stem}.log"
            try:
                fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                _lock_fd(fd)
                return stem, candidate, fd
            except FileExistsError:
                index += 1

    @property
    def path(self) -> Path:
        return self._path

    @property
    def stem(self) -> str:
        return self._stem

    @property
    def crash_path(self) -> Path:
        return self._crash_path

    def _rotate_locked(self) -> None:
        # 先备好并锁定新文件再改名：失败时已有两段不受影响，也不会被清理逻辑误删
        next_path = self._path.with_suffix(".next")
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            new_fd = os.open(next_path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o644)
        except OSError:
            return
        _lock_fd(new_fd)
        retired_fd = self._fd
        try:
            # 日志文件可能在运行中被用户删除
            if self._path.exists():
                os.replace(self._path, self._prev_path)
            os.replace(next_path, self._path)
            self._fd = new_fd
            self._size = 0
        except OSError:
            retired_fd = new_fd
        os.close(retired_fd)

    def write_line(self, text: str) -> None:
        line = text if text.endswith("\n") else f"{text}\n"
        data = line.encode("utf-8", errors="replace")
        with self._lock:
            if self._closed or self._fd is None:
                return
            if self._size > 0 and self._size + len(data) > self._max_bytes:
                self._rotate_locked()
            try:
                view = memoryview(data)
                written = 0
                while written < len(data):
                    n = os.write(self._fd, view[written:])
                    if n <= 0:
                        break
                    written += n
                self._size += written
            except OSError:
                pass

    def flush(self) -> None:
        with self._lock:
            if self._closed or self._fd is None:
                return
            try:
                os.fsync(self._fd)
            except OSError:
                pass

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            fd = self._fd
            self._fd = None
            try:
                if self._size == 0 and not self._prev_path.exists():
                    self._path.unlink(missing_ok=True)
                os.close(fd)
            except OSError:
                pass

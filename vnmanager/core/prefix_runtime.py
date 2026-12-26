from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, Optional

from core import config

logger = logging.getLogger(__name__)

# 程序管理的环境变量，不得被全局或容器默认环境变量覆盖
MANAGED_ENV_KEYS = frozenset({
    "WINEPREFIX",
    "WINE",
    "PROTONPATH",
    "GAMEID",
    "STORE",
    "WINEARCH",
    "PWD",
})


def collect_global_env_vars(settings) -> dict[str, str]:
    """从设置中收集已开启的全局环境变量。"""
    enabled = settings.get(config.USER_CONF_GLOBAL_VARIABLES, {}) or {}
    definitions = settings.get(config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES) or []
    return {
        str(var["key"]): str(var.get("value", ""))
        for var in definitions
        if var.get("key") and enabled.get(var.get("id"))
    }


def merge_layered_env(
    base_env: dict[str, str],
    *,
    global_env: dict[str, str] | None = None,
    prefix_env: dict[str, str] | None = None,
    game_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """按 全局 < 容器 < 游戏 合并环境变量；受管变量只允许由游戏单独指定。"""
    merged = dict(base_env)
    for layer in (global_env, prefix_env):
        if isinstance(layer, dict):
            merged.update(
                {str(k): str(v) for k, v in layer.items() if k and k not in MANAGED_ENV_KEYS}
            )
    merged.update(game_env or {})
    return merged


class PrefixBusyError(RuntimeError):
    """容器正在被其他操作占用。"""


_busy_lock = threading.Lock()
_busy_prefixes: dict[str, str] = {}


def normalize_prefix_key(prefix_path: str | Path) -> str:
    """将容器路径归一化为占用登记表键。"""
    raw = str(prefix_path or "").strip()
    if not raw:
        return ""
    try:
        return str(Path(raw).resolve())
    except OSError:
        return os.path.normpath(raw)


def wanted_prefix_entries(prefix_path: str | Path) -> set[bytes]:
    """返回匹配该容器的 WINEPREFIX 环境变量条目集合（含 Proton 的 /pfx 子目录）。"""
    normalized = str(prefix_path or "").rstrip("/")
    if not normalized:
        return set()
    return {
        f"WINEPREFIX={normalized}".encode(),
        f"WINEPREFIX={normalized}/pfx".encode(),
    }


def pid_in_prefix(pid_dir: Path, wanted: set[bytes]) -> bool:
    """判断指定 /proc/<pid> 的 environ 是否属于目标容器。"""
    if not wanted:
        return False
    try:
        environ = (pid_dir / "environ").read_bytes().split(b"\0")
    except OSError:
        return False
    return any(entry.rstrip(b"/") in wanted for entry in environ)


# 随环境变量传给游戏拉起的所有子进程，用于识别同一次启动
GAME_SESSION_ENV = "VNM_GAME_SESSION"

# 等本次启动的 Windows 程序全部退出，判定规则与 is_session_program 一致
SESSION_WAIT_SCRIPT = r"""
"$@"
code=$?
session_alive() {
    for file in $(grep -lzxF -- "VNM_GAME_SESSION=$VNM_GAME_SESSION" /proc/[0-9]*/environ 2>/dev/null); do
        dir=${file%/environ}
        exe=$(readlink "$dir/exe" 2>/dev/null) || continue
        case ${exe##*/} in
            wineserver*) continue ;;
            wine*) ;;
            *) continue ;;
        esac
        program=$(tr '\0' '\n' < "$dir/cmdline" 2>/dev/null | head -n 1 | tr '[:upper:]' '[:lower:]')
        case $program in
            ''|'c:\windows\'*) ;;
            *) return 0 ;;
        esac
    done
    return 1
}
while session_alive; do sleep 1; done
exit "$code"
"""


def is_session_program(pid_dir: Path, session_id: str) -> bool:
    """判断进程是否为该次启动拉起的 Windows 程序，不含 Wine 自带服务与外层包装进程。"""
    if not session_id:
        return False
    try:
        if f"{GAME_SESSION_ENV}={session_id}".encode() not in (pid_dir / "environ").read_bytes().split(b"\0"):
            return False
        loader = os.path.basename(os.readlink(pid_dir / "exe"))
        program = (pid_dir / "cmdline").read_bytes().split(b"\0", 1)[0].lower()
    except OSError:
        return False
    if not loader.startswith("wine") or loader.startswith("wineserver"):
        return False
    return bool(program) and not program.startswith(b"c:\\windows\\")


def iter_prefix_pids(prefix_path: str | Path, proc_root: Path | None = None) -> Iterator[int]:
    """遍历 /proc 中属于指定容器的 Wine / Proton 及包装进程。"""
    wanted = wanted_prefix_entries(prefix_path)
    if not wanted:
        return

    root = Path(proc_root) if proc_root is not None else Path("/proc")
    my_pid = str(os.getpid())
    try:
        for pid_dir in root.iterdir():
            if not pid_dir.name.isdigit() or pid_dir.name == my_pid:
                continue
            if pid_in_prefix(pid_dir, wanted):
                yield int(pid_dir.name)
    except OSError as exc:
        logger.debug("扫描 %s 检查容器运行状态失败: %s", root, exc)


def is_prefix_running(prefix_path: str | Path, proc_root: Path | None = None) -> bool:
    """判断指定容器内是否仍有存活进程。"""
    return next(iter_prefix_pids(prefix_path, proc_root), None) is not None


def run_cancellable_command(
    cmd: list[str],
    env: dict[str, str],
    cancel_event: Optional[threading.Event] = None,
    log: Optional[Callable[[str], None]] = None,
) -> None:
    """运行可取消的容器命令，非零退出时附带末尾输出。"""
    proc = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    tail: deque[str] = deque(maxlen=10)

    def _drain() -> None:
        with proc.stdout:
            for line in proc.stdout:
                text = line.strip()
                if text:
                    tail.append(text)
                    if log is not None:
                        log(text)

    # wineserver 会继承管道并晚于主进程退出，只能独立读取，不能等到 EOF
    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()

    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            raise RuntimeError("Operation cancelled.")
        time.sleep(0.05)

    if proc.returncode != 0:
        reader.join(timeout=1)
        detail = "\n".join(tail) or f"exit code {proc.returncode}"
        raise RuntimeError(f"Command failed: {detail}")


def wait_prefix_idle(
    prefix_path: str | Path,
    timeout: float = 20.0,
    cancel_event: threading.Event | None = None,
) -> bool:
    """等待容器空闲；wineserver 会在最后一个进程退出后残留数秒。"""
    deadline = time.monotonic() + timeout
    while is_prefix_running(prefix_path):
        if time.monotonic() >= deadline or (cancel_event is not None and cancel_event.is_set()):
            return False
        time.sleep(0.2)
    return True


def kill_prefix_processes(prefix_path: str | Path, timeout: float = 10.0) -> bool:
    """强制结束容器内全部进程，返回容器是否已空闲。"""
    deadline = time.monotonic() + timeout
    while pids := list(iter_prefix_pids(prefix_path)):
        if time.monotonic() >= deadline:
            return False
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError as exc:
                logger.debug("结束容器进程 %s 失败: %s", pid, exc)
        time.sleep(0.2)
    return True


def is_prefix_busy(prefix_path: str | Path) -> bool:
    """判断指定容器当前是否处于操作占用中。"""
    key = normalize_prefix_key(prefix_path)
    if not key:
        return False
    with _busy_lock:
        return key in _busy_prefixes


def get_prefix_busy_reason(prefix_path: str | Path) -> str:
    """返回容器当前占用原因，未占用返回空串。"""
    key = normalize_prefix_key(prefix_path)
    if not key:
        return ""
    with _busy_lock:
        return _busy_prefixes.get(key, "")


def acquire_prefix(prefix_path: str | Path, reason: str = "") -> str:
    """登记容器占用，已占用时抛 PrefixBusyError。"""
    key = normalize_prefix_key(prefix_path)
    if not key:
        raise ValueError("Prefix path cannot be empty.")
    with _busy_lock:
        current = _busy_prefixes.get(key)
        if current is not None:
            detail = f" ({current})" if current else ""
            raise PrefixBusyError(f"Prefix '{prefix_path}' is busy{detail}.")
        _busy_prefixes[key] = str(reason or "operation")
    return key


def release_prefix(key: str) -> None:
    """释放指定键的容器占用。"""
    if not key:
        return
    with _busy_lock:
        _busy_prefixes.pop(key, None)


@contextmanager
def prefix_busy(prefix_path: str | Path, reason: str = "") -> Iterator[None]:
    """线程安全的容器占用上下文管理器。"""
    key = acquire_prefix(prefix_path, reason=reason)
    try:
        yield
    finally:
        release_prefix(key)

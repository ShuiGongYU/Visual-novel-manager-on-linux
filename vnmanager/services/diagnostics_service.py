from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
import re
import shlex
import tempfile
from typing import Any, Callable, Optional
import zipfile

from PySide6.QtCore import Signal

from core import config
from core.game_log import game_log_dir
from core.game_manager import GameManager
from core.log_redaction import REDACTED, format_command, is_sensitive_env_name, redact_text
from core.log_store import GAME_KEEP_SESSIONS, LogSession, list_sessions
from core.prefix_manager import PrefixManager
from core.system_utils import SystemUtils
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

APP_DIAGNOSTICS_KEEP = 3
_READ_CHUNK_CHARS = 256 * 1024

_SEP = r"(?:/|\\{1,2})"
_PATH_END = r"(?![\w-])"


@lru_cache(maxsize=1)
def _private_path_patterns(home: Path) -> tuple[re.Pattern[str], re.Pattern[str]]:
    home_path = _SEP.join(re.escape(part) for part in home.parts[1:])
    return (
        re.compile(rf"(?i)(?<![\w.~-])(?:Z:)?{_SEP}{home_path}{_PATH_END}"),
        # 只认固定的父目录，避免用户名恰好是 games 之类时误伤其他路径
        re.compile(rf"(?i)\b((?:users|home|media){_SEP}){re.escape(home.name)}{_PATH_END}"),
    )


def _sanitize_text(text: str) -> str:
    cleaned = redact_text(text)
    home = Path.home()
    if not home.name:
        return cleaned
    home_re, user_re = _private_path_patterns(home)
    return user_re.sub(r"\1<user>", home_re.sub("~", cleaned))


def _sanitize_command_str(text: str) -> str:
    try:
        masked = format_command(shlex.split(text))
    except ValueError:
        return REDACTED
    # 重新拼接会吃掉 Windows 路径里的反斜杠，没有敏感变量时保留原文
    return _sanitize_text(masked if REDACTED in masked else text)


def _sanitize_env(raw_env: Any) -> dict[str, str]:
    if not isinstance(raw_env, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in sorted(raw_env.items()):
        name = str(key)
        result[name] = REDACTED if is_sensitive_env_name(name) else _sanitize_text(str(value))
    return result


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        return _sanitize_text(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v) for v in value]
    return value


def _build_game_config(game_name: str) -> Optional[dict[str, Any]]:
    game = GameManager.get_game(game_name)
    if game is None:
        return None
    return {
        "prefix": _sanitize_text(game.prefix),
        "path": _sanitize_text(game.path),
        "umu_gameid": _sanitize_text(game.umu_gameid),
        "umu_store": _sanitize_text(game.umu_store),
        "arguments": _sanitize_command_str(game.arguments),
        "pre_launch_args": _sanitize_command_str(game.pre_launch_args),
        "pre_launch_script": _sanitize_command_str(game.pre_launch_script),
        "pre_launch_script_wait": bool(game.pre_launch_script_wait),
        "exit_script": _sanitize_command_str(game.exit_script),
        "disable_network": bool(game.disable_network),
        "gamescope": {
            "enabled": _sanitize_text(game.gamescope.enabled),
            "parameters": _sanitize_command_str(game.gamescope.parameters),
        },
        "rtUpscaler": {
            "enabled": _sanitize_text(game.rtUpscaler.enabled),
            "parameters": _sanitize_command_str(game.rtUpscaler.parameters),
        },
        "pc98": _sanitize_value(asdict(game.pc98)),
        "dlloverride": {
            str(k): _sanitize_text(str(v))
            for k, v in sorted((game.dlloverride or {}).items())
        },
        "envvar": _sanitize_env(game.envvar),
    }


def _build_prefix_config(game_name: str) -> Optional[dict[str, Any]]:
    game = GameManager.get_game(game_name)
    prefix_info = PrefixManager.resolve_prefix_info(game.prefix) if game else None
    if not prefix_info:
        return None
    allowed = (
        "type",
        "path",
        "runner",
        "codecs",
        "winetricks",
        "fonts",
        "wayland",
        "dpi",
        "threetwop",
        "dxvk",
        "bundled",
    )
    data = {key: _sanitize_value(prefix_info[key]) for key in allowed if key in prefix_info}
    data["envvar"] = _sanitize_env(prefix_info.get("envvar"))
    return data


def _write_json(zf: zipfile.ZipFile, arcname: str, payload: dict[str, Any]) -> None:
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    zf.writestr(arcname, content.encode("utf-8", errors="replace"))


def _write_config(zf: zipfile.ZipFile, arcname: str, build: Callable[[], Optional[dict[str, Any]]]) -> None:
    """配置损坏时写入原因并继续，此时更需要拿到日志。"""
    try:
        payload = build()
    except Exception as exc:
        logger.exception("Failed to export %s", arcname)
        payload = {"error": _sanitize_text(f"{type(exc).__name__}: {exc}")}
    if payload is not None:
        _write_json(zf, arcname, payload)


def _write_log(zf: zipfile.ZipFile, arcname: str, path: Path) -> None:
    try:
        src = open(path, "r", encoding="utf-8", errors="replace")
    except OSError as exc:
        # 导出期间日志可能被轮转或清理
        logger.warning("跳过无法读取的诊断日志 '%s': %s", path, exc)
        return
    with src, zf.open(arcname, "w") as dst:
        while lines := src.readlines(_READ_CHUNK_CHARS):
            dst.write(_sanitize_text("".join(lines)).encode("utf-8"))


def _write_session(zf: zipfile.ZipFile, basename: str, session: LogSession) -> None:
    *previous, current = session.segments
    for path in previous:
        _write_log(zf, f"{basename}.1.log", path)
    _write_log(zf, f"{basename}.log", current)


def list_diagnostics_contents(game_name: Optional[str] = None) -> list[str]:
    """返回诊断包将包含的条目机器标识，供界面在保存前展示。"""
    items = ["system_info", "app_logs", "crash_logs"]
    if game_name:
        items.extend(["game_logs", "game_config", "prefix_config"])
    return items


def build_diagnostics_zip(target: Path | str, game_name: Optional[str] = None) -> None:
    """采集脱敏诊断信息并原子写入目标 zip 文件。"""
    target_path = Path(target)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    system_payload = {
        "system": _sanitize_value(SystemUtils.get_system_info()),
        "software": _sanitize_value(SystemUtils.get_software_support()),
    }

    tmp_fd, tmp_name = tempfile.mkstemp(
        dir=target_path.parent,
        prefix=".vnmanager-diag-",
        suffix=".zip",
    )
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)

    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            _write_json(zf, "system_info.json", system_payload)

            for index, session in enumerate(list_sessions(config.APP_LOGS_DIR)[:APP_DIAGNOSTICS_KEEP], start=1):
                if session.segments:
                    _write_session(zf, f"app_logs/app-{index:02d}", session)
                if session.crashed:
                    _write_log(zf, f"crash_logs/crash-{index:02d}.crash", session.crash_path)

            if game_name:
                for index, session in enumerate(list_sessions(game_log_dir(game_name))[:GAME_KEEP_SESSIONS], start=1):
                    if session.segments:
                        _write_session(zf, f"game_logs/run-{index:02d}", session)

                _write_config(zf, "game_config.json", lambda: _build_game_config(game_name))
                _write_config(zf, "prefix_config.json", lambda: _build_prefix_config(game_name))

        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class DiagnosticsWorker(ManagedThread):
    """后台生成诊断包 zip 文件。"""

    critical_on_exit = True

    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, target: Path | str, game_name: Optional[str] = None, parent=None) -> None:
        super().__init__(parent)
        self._target = Path(target)
        self._game_name = game_name

    def run(self) -> None:
        try:
            build_diagnostics_zip(self._target, self._game_name)
            self.succeeded.emit(str(self._target))
        except Exception as exc:
            logger.exception("Failed to build diagnostics package")
            self.failed.emit(str(exc))

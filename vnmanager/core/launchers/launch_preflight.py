from __future__ import annotations

import logging
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Iterable, Optional

from core.prefix_runtime import get_prefix_busy_reason, is_prefix_busy, merge_layered_env
from core.runner_manager import RunnerManagerInterface

logger = logging.getLogger(__name__)

# 秒退判定窗口（秒）
QUICK_EXIT_THRESHOLD_SECONDS = 5.0

# 高置信度 Wine 致命启动错误，允许在退出码为 0 时判定启动崩溃
_FATAL_LOG_PATTERNS = (
    re.compile(r"wine:\s*failed to open\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*could not load\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*cannot find\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*bad exe format\b.*", re.IGNORECASE),
)

# 通用错误特征，仅在进程以非零退出码退出时用于提取关键日志行
_NONZERO_LOG_PATTERNS = (
    re.compile(r"exec format error.*", re.IGNORECASE),
    re.compile(r"cannot execute binary file.*", re.IGNORECASE),
    re.compile(r"no such file or directory.*", re.IGNORECASE),
)

_SAFE_DEFAULT_LOCALES = frozenset({"c", "posix", "c.utf8"})


@dataclass(frozen=True)
class LaunchIssue:
    code: str
    severity: str  # "error" | "warning"
    message: str
    suggestion: str = ""
    params: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LaunchCrashInfo:
    elapsed_seconds: float
    returncode: Optional[int]
    log_line: str = ""
    is_fatal_log: bool = False
    is_failed_to_open: bool = False


def _normalize_locale(value: str) -> str:
    return value.strip().lower().replace("-", "").replace("_", "")


def get_system_locales() -> Optional[set[str]]:
    """读取系统已安装的 locale 列表；不可用时返回 None 以避免误报。"""
    try:
        result = subprocess.run(
            ["locale", "-a"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("无法读取系统 locale 列表，跳过 locale 预检: %s", exc)
        return None

    if result.returncode != 0:
        return None

    locales = {
        _normalize_locale(line)
        for line in result.stdout.splitlines()
        if line.strip()
    }
    return locales or None


def is_locale_installed(
    locale_value: str,
    available_locales: Optional[Iterable[str]],
) -> bool:
    """判断 locale 是否已安装；列表不可读时返回 True 以避免误报。"""
    available = {_normalize_locale(item) for item in available_locales or () if item}
    norm = _normalize_locale(locale_value)
    return not norm or not available or norm in _SAFE_DEFAULT_LOCALES or norm in available


def _has_non_ascii(value: str) -> bool:
    return any(ord(ch) > 127 for ch in value)


def _check_env_locales(
    game_path: str,
    envvar: dict,
    available_locales: Optional[Iterable[str]],
) -> list[LaunchIssue]:
    if not envvar:
        return []

    if available_locales is None:
        available_locales = get_system_locales()
    available = set(available_locales or ())

    issues: list[LaunchIssue] = []
    seen_missing: set[str] = set()
    has_non_ascii = _has_non_ascii(game_path)
    for key in ("LC_ALL", "LANG"):
        raw = str(envvar.get(key, "") or "").strip()
        if is_locale_installed(raw, available):
            continue
        if raw in seen_missing:
            continue
        seen_missing.add(raw)

        if has_non_ascii:
            msg = (
                f"Locale '{raw}' from {key} is not installed, and the game path contains "
                "non-ASCII characters. Wine may fall back to ASCII and fail to open the file."
            )
            code = "missing_locale_non_ascii"
        else:
            msg = (
                f"Locale '{raw}' from {key} is not installed. "
                "The application may fall back to ASCII and display garbled text."
            )
            code = "missing_locale"
        suggestion = (
            f"Generate '{raw}' using your distribution's tools (for example, locale-gen), "
            f"or remove/change {key} in settings."
        )
        issues.append(
            LaunchIssue(
                code=code,
                severity="warning",
                message=msg,
                suggestion=suggestion,
                params={"key": key, "value": raw},
            )
        )
    return issues


class LaunchPreflight:
    """启动前轻量环境校验。"""

    @staticmethod
    def check(
        game_card,
        prefix_info: Optional[dict],
        available_locales: Optional[Iterable[str]] = None,
        *,
        global_env: Optional[dict[str, str]] = None,
    ) -> list[LaunchIssue]:
        issues: list[LaunchIssue] = []
        game_path = str(getattr(game_card, "path", "") or "").strip()

        if not game_path or not os.path.isfile(game_path):
            display_path = game_path or "(empty)"
            issues.append(
                LaunchIssue(
                    code="missing_executable",
                    severity="error",
                    message=f"Executable not found: {display_path}",
                    suggestion="Select a valid executable path in game settings.",
                    params={"path": display_path},
                )
            )

        if not prefix_info:
            prefix_name = str(getattr(game_card, "prefix", "") or "")
            issues.append(
                LaunchIssue(
                    code="missing_prefix",
                    severity="error",
                    message=f"Prefix configuration not found: {prefix_name}",
                    suggestion="Select a valid prefix in game settings.",
                    params={"prefix": prefix_name},
                )
            )
        else:
            prefix_type = str(prefix_info.get("type", "") or "").lower()
            prefix_path = str(prefix_info.get("path", "") or "").strip()
            runner = str(prefix_info.get("runner", "") or "").strip()
            if prefix_type in ("wine", "proton"):
                if prefix_path and is_prefix_busy(prefix_path):
                    reason = get_prefix_busy_reason(prefix_path)
                    issues.append(
                        LaunchIssue(
                            code="prefix_busy",
                            severity="error",
                            message=f"Prefix is busy ({reason}). Please wait for the current operation to finish.",
                            suggestion="Wait until backup, restore, clone, DXVK or runner change completes.",
                            params={"prefix": str(getattr(game_card, "prefix", "") or ""), "reason": reason},
                        )
                    )
                if runner and os.path.isabs(runner):
                    if not RunnerManagerInterface.is_runner_valid(runner):
                        issues.append(
                            LaunchIssue(
                                code="missing_runner",
                                severity="error",
                                message=f"Runner path not found or invalid: {runner}",
                                suggestion="Reinstall the runner or choose another one for this prefix.",
                                params={"runner": runner},
                            )
                        )

        prefix_env = prefix_info.get("envvar") if isinstance(prefix_info, dict) else None
        game_env = getattr(game_card, "envvar", None)
        merged_env = merge_layered_env(
            {},
            global_env=global_env if isinstance(global_env, dict) else None,
            prefix_env=prefix_env if isinstance(prefix_env, dict) else None,
            game_env=game_env if isinstance(game_env, dict) else None,
        )
        if merged_env:
            issues.extend(_check_env_locales(game_path, merged_env, available_locales))

        return issues


def format_preflight_issues(issues: Iterable[LaunchIssue]) -> str:
    """将预检问题列表格式化为英文可读文本。"""
    parts: list[str] = []
    for issue in issues:
        if issue.suggestion:
            parts.append(f"• {issue.message}\n  Suggestion: {issue.suggestion}")
        else:
            parts.append(f"• {issue.message}")
    return "\n\n".join(parts)


def _match_log_line(log_text: str, patterns: tuple[re.Pattern[str], ...]) -> str:
    for line in reversed(log_text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        for pattern in patterns:
            if pattern.search(stripped):
                return stripped
    return ""


def detect_launch_crash(
    log_text: str,
    returncode: Optional[int],
    elapsed_seconds: float,
    quick_exit_threshold: float = QUICK_EXIT_THRESHOLD_SECONDS,
) -> Optional[LaunchCrashInfo]:
    """若进程在启动后短时间内异常退出，返回结构化崩溃信息；正常退出返回 None。"""
    if elapsed_seconds > quick_exit_threshold:
        return None

    text = log_text or ""
    fatal_line = _match_log_line(text, _FATAL_LOG_PATTERNS)
    has_nonzero_exit = returncode is not None and returncode != 0
    if not has_nonzero_exit and not fatal_line:
        return None

    if fatal_line:
        return LaunchCrashInfo(
            elapsed_seconds=elapsed_seconds,
            returncode=returncode,
            log_line=fatal_line,
            is_fatal_log=True,
            is_failed_to_open="failed to open" in fatal_line.lower(),
        )

    matched_line = _match_log_line(text, _NONZERO_LOG_PATTERNS)
    if not matched_line:
        tail_lines = [line.strip() for line in text.splitlines() if line.strip()]
        if tail_lines:
            matched_line = tail_lines[-1]

    return LaunchCrashInfo(
        elapsed_seconds=elapsed_seconds,
        returncode=returncode,
        log_line=matched_line,
        is_fatal_log=False,
        is_failed_to_open=False,
    )


def format_launch_crash_summary(info: LaunchCrashInfo) -> str:
    """将结构化崩溃信息格式化为英文可读摘要。"""
    exit_label = f"exit code {info.returncode}" if info.returncode is not None else "abnormal exit"
    details = [f"Process exited {info.elapsed_seconds:.1f}s after launch ({exit_label})."]

    if info.log_line:
        label = "Key log" if info.is_fatal_log else "Last log"
        details.append(f"{label}: {info.log_line}")
        if info.is_failed_to_open:
            details.append(
                "Hint: verify the executable path and ensure the configured locale is installed."
            )
    return "\n".join(details)


def extract_launch_error_summary(
    log_text: str,
    returncode: Optional[int],
    elapsed_seconds: float,
    quick_exit_threshold: float = QUICK_EXIT_THRESHOLD_SECONDS,
) -> Optional[str]:
    """若进程在启动后短时间内异常退出，返回英文可读错误摘要；正常退出返回 None。"""
    info = detect_launch_crash(
        log_text,
        returncode,
        elapsed_seconds,
        quick_exit_threshold=quick_exit_threshold,
    )
    if info is None:
        return None
    return format_launch_crash_summary(info)

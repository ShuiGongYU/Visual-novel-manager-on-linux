from __future__ import annotations

import logging
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

# 秒退判定窗口（秒）
QUICK_EXIT_THRESHOLD_SECONDS = 5.0

_FATAL_LOG_PATTERNS = (
    re.compile(r"wine:\s*failed to open\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*could not load\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*cannot find\b.*", re.IGNORECASE),
    re.compile(r"wine:\s*bad exe format\b.*", re.IGNORECASE),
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
        normalized_available = get_system_locales()
    else:
        normalized_available = {_normalize_locale(item) for item in available_locales if item}

    if not normalized_available:
        return []

    issues: list[LaunchIssue] = []
    seen_missing: set[str] = set()
    for key in ("LC_ALL", "LANG"):
        raw = str(envvar.get(key, "") or "").strip()
        if not raw:
            continue
        norm = _normalize_locale(raw)
        if norm in _SAFE_DEFAULT_LOCALES or norm in normalized_available:
            continue
        if raw in seen_missing:
            continue
        seen_missing.add(raw)

        if _has_non_ascii(game_path):
            msg = (
                f"环境变量 {key}={raw} 对应的 locale 在系统中未安装，"
                "且游戏路径包含非 ASCII 字符，Wine 可能退回 ASCII 导致无法打开文件。"
            )
        else:
            msg = (
                f"环境变量 {key}={raw} 对应的 locale 在系统中未安装，"
                "程序可能退回 ASCII 并出现乱码或异常。"
            )
        suggestion = (
            f"请在系统中生成 {raw}（例如在 /etc/locale.gen 取消注释后执行 sudo locale-gen），"
            f"或在游戏设置中移除/更换 {key}。"
        )
        issues.append(
            LaunchIssue(
                code="missing_locale",
                severity="warning",
                message=msg,
                suggestion=suggestion,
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
    ) -> list[LaunchIssue]:
        issues: list[LaunchIssue] = []
        game_path = str(getattr(game_card, "path", "") or "").strip()

        if not game_path or not os.path.isfile(game_path):
            issues.append(
                LaunchIssue(
                    code="missing_executable",
                    severity="error",
                    message=f"可执行文件不存在：{game_path or '(空)'}",
                    suggestion="请在游戏设置中重新指定有效的主程序路径。",
                )
            )

        if not prefix_info:
            issues.append(
                LaunchIssue(
                    code="missing_prefix",
                    severity="error",
                    message=f"找不到 Prefix 配置：{getattr(game_card, 'prefix', '')}",
                    suggestion="请在游戏设置中重新选择有效的 Prefix。",
                )
            )
        else:
            prefix_type = str(prefix_info.get("type", "") or "").lower()
            runner = str(prefix_info.get("runner", "") or "").strip()
            if prefix_type in ("wine", "proton") and runner and os.path.isabs(runner):
                if not os.path.exists(runner):
                    issues.append(
                        LaunchIssue(
                            code="missing_runner",
                            severity="error",
                            message=f"Runner 路径不存在：{runner}",
                            suggestion="请在 Runner 管理中重新安装或为该 Prefix 更换 Runner。",
                        )
                    )

        envvar = getattr(game_card, "envvar", None) or {}
        if isinstance(envvar, dict):
            issues.extend(_check_env_locales(game_path, envvar, available_locales))

        return issues


def format_preflight_issues(issues: Iterable[LaunchIssue]) -> str:
    """将预检问题列表格式化为可读文本。"""
    parts: list[str] = []
    for issue in issues:
        if issue.suggestion:
            parts.append(f"• {issue.message}\n  建议：{issue.suggestion}")
        else:
            parts.append(f"• {issue.message}")
    return "\n\n".join(parts)


def _find_fatal_log_line(log_text: str) -> str:
    for line in reversed(log_text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        for pattern in _FATAL_LOG_PATTERNS:
            if pattern.search(stripped):
                return stripped
    return ""


def extract_launch_error_summary(
    log_text: str,
    returncode: Optional[int],
    elapsed_seconds: float,
    quick_exit_threshold: float = QUICK_EXIT_THRESHOLD_SECONDS,
) -> Optional[str]:
    """若进程在启动后短时间内异常退出，返回可读错误摘要；正常退出返回 None。"""
    if elapsed_seconds > quick_exit_threshold:
        return None

    fatal_line = _find_fatal_log_line(log_text or "")
    has_nonzero_exit = returncode is not None and returncode != 0
    if not has_nonzero_exit and not fatal_line:
        return None

    details: list[str] = []
    exit_label = f"退出码 {returncode}" if returncode is not None else "异常退出"
    details.append(f"进程在启动后 {elapsed_seconds:.1f} 秒内退出（{exit_label}）。")

    if fatal_line:
        details.append(f"关键日志：{fatal_line}")
        if "failed to open" in fatal_line.lower():
            details.append("提示：请检查可执行文件路径是否有效，以及系统是否安装了配置的 locale。")
    else:
        tail_lines = [line.strip() for line in (log_text or "").splitlines() if line.strip()]
        if tail_lines:
            details.append(f"最后日志：{tail_lines[-1]}")

    return "\n".join(details)

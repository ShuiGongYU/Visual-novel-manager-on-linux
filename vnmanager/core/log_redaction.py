from __future__ import annotations

import logging
import os
import re
import shlex
import threading
from typing import Iterable, Mapping, Optional, Sequence

from core import config
from core.settings_manager import SettingsManager

REDACTED = "[REDACTED]"
_MIN_SECRET_LEN = 6

_FIELD_ALT = (
    r"\w*(?:token|secret|password|passwd|passphrase|cookie|credentials?|api_?key)"
    r"|\w+_(?:key|pass|auth)|device_code"
)
_URL_PARAM_RE = re.compile(
    rf"(?i)((?:\b(?:{_FIELD_ALT})|[?&](?:key|code))=)[^&\s'\"#<>)\]]+"
)
# 不含 key 与 code：环境变量配置也用 key 作字段名，替换后无法排查
_QUOTED_FIELD_RE = re.compile(
    rf"(?i)(\b(?:{_FIELD_ALT})['\"]?\s*[:=]\s*)(['\"])(?:\\.|(?!\2).)*\2"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)(['\"]?authorization['\"]?\s*[:=]\s*['\"]?)(?:(?:bearer|basic|token)\s+)?[^\s'\",}\]]+"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[^\s'\",}\]]+")
_NAMED_ARG_RE = re.compile(r"((?:--env=|--?)?([A-Za-z_][\w-]*))(=?)")

_ENV_PREFIX_ALLOWLIST = (
    "WINE",
    "PROTON",
    "DXVK",
    "VKD3D",
    "UMU",
    "STEAM",
    "GAMEID",
    "LANG",
    "LC_",
)
_SENSITIVE_ENV_SUFFIXES = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "PASSPHRASE")
_SENSITIVE_ENV_PARTS = frozenset({"PASS", "COOKIE", "CREDENTIAL", "CREDENTIALS", "AUTH"})

_runtime_lock = threading.RLock()
_runtime_secrets: set[str] = set()


def redact_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    """移除文本中的已知凭据值，避免写入日志或异常信息。"""
    cleaned = str(text or "")
    for secret in secrets:
        token = str(secret or "").strip()
        if token:
            cleaned = cleaned.replace(token, REDACTED)
    return cleaned


def register_secret(value: str) -> None:
    """登记运行时密钥（如缓存的 access token），用于日志脱敏。"""
    token = str(value or "").strip()
    if len(token) < _MIN_SECRET_LEN:
        return
    with _runtime_lock:
        _runtime_secrets.add(token)


def clear_registered_secrets() -> None:
    """清空已登记的运行时密钥。"""
    with _runtime_lock:
        _runtime_secrets.clear()


def _collect_saved_secrets() -> list[str]:
    """只读取 SettingsManager 已加载到内存中的设置，避免触发磁盘读写或日志递归。"""
    instance = SettingsManager._instance
    if instance is None:
        return []
    settings = getattr(instance, "_settings", None)
    if not isinstance(settings, dict):
        return []

    values: list[str] = []
    sgdb = settings.get(config.USER_CONF_SGDB_API_KEY)
    if isinstance(sgdb, str):
        values.append(sgdb)

    metadata = settings.get(config.USER_CONF_METADATA)
    if isinstance(metadata, dict):
        tok = metadata.get(config.USER_CONF_METADATA_BANGUMI_TOKEN)
        if isinstance(tok, str):
            values.append(tok)

    accounts = settings.get(config.USER_CONF_ACCOUNTS)
    if isinstance(accounts, dict):
        for key in (
            config.USER_CONF_ACCOUNTS_VNDB_TOKEN,
            config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN,
            config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN,
        ):
            val = accounts.get(key)
            if isinstance(val, str):
                values.append(val)

    savedata = settings.get(config.USER_CONF_SAVEDATA)
    if isinstance(savedata, dict):
        for key in (
            config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET,
            config.USER_CONF_SAVEDATA_GDRIVE_REFRESH_TOKEN,
        ):
            val = savedata.get(key)
            if isinstance(val, str):
                values.append(val)

    return values


def _collect_all_secrets() -> list[str]:
    collected: set[str] = set()
    for raw in _collect_saved_secrets():
        token = raw.strip()
        if len(token) >= _MIN_SECRET_LEN:
            collected.add(token)
    with _runtime_lock:
        for token in _runtime_secrets:
            if len(token) >= _MIN_SECRET_LEN:
                collected.add(token)
    # 按长度降序替换，防止短密钥是长密钥子串导致残留
    return sorted(collected, key=len, reverse=True)


def redact_text(text: str) -> str:
    """对日志文本依次执行已知密钥、URL 参数、JSON/dict 字段和认证头脱敏。"""
    cleaned = str(text if text is not None else "")
    if not cleaned:
        return cleaned

    for secret in _collect_all_secrets():
        cleaned = cleaned.replace(secret, REDACTED)

    cleaned = _URL_PARAM_RE.sub(rf"\1{REDACTED}", cleaned)
    cleaned = _QUOTED_FIELD_RE.sub(rf"\1\2{REDACTED}\2", cleaned)
    cleaned = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", cleaned)
    cleaned = _BEARER_RE.sub(rf"\1{REDACTED}", cleaned)
    return cleaned


def is_sensitive_env_name(name: str) -> bool:
    """按变量名下划线分段判断是否为敏感环境变量。"""
    parts = str(name or "").upper().split("_")
    return any(part in _SENSITIVE_ENV_PARTS or part.endswith(_SENSITIVE_ENV_SUFFIXES) for part in parts)


def format_command(command: Sequence[str]) -> str:
    """拼接命令行供日志使用，隐藏环境变量与选项中携带的敏感值。"""
    parts: list[str] = []
    mask_next = False
    for raw in command:
        part = str(raw)
        if mask_next and not part.startswith("-"):
            part = REDACTED
        mask_next = False
        match = _NAMED_ARG_RE.match(part)
        if match and is_sensitive_env_name(match[2].replace("-", "_")):
            if match[3]:
                part = f"{match[1]}={REDACTED}"
            else:
                mask_next = part.startswith("-") and match.end() == len(part)
        parts.append(part)
    return shlex.join(parts)


def describe_env(
    env: Mapping[str, str],
    baseline: Optional[Mapping[str, str]] = None,
) -> list[tuple[str, str]]:
    """只返回相对 baseline 有变化的变量和图形/运行器/语言白名单前缀变量，敏感值脱敏。"""
    base = os.environ if baseline is None else baseline
    result: list[tuple[str, str]] = []
    for key in sorted(env.keys()):
        value = str(env[key])
        changed = key not in base or str(base.get(key)) != value
        allowed_prefix = key.startswith(_ENV_PREFIX_ALLOWLIST)
        if not (changed or allowed_prefix):
            continue
        display_value = REDACTED if is_sensitive_env_name(key) else redact_text(value)
        result.append((key, display_value))
    return result


class RedactingFormatter(logging.Formatter):
    """对最终格式化输出（含异常堆栈）执行脱敏的日志格式化器。"""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return redact_text(formatted)

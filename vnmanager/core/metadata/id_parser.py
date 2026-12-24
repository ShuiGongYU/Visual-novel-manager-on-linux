from __future__ import annotations

import re
from urllib.parse import urlparse

_VNDB_PLAIN_RE = re.compile(r"^v?(\d+)$", re.IGNORECASE)
_VNDB_URL_PATH_RE = re.compile(r"^/v?(\d+)(?:/|$)", re.IGNORECASE)

_BANGUMI_HOSTS = frozenset({"bgm.tv", "bangumi.tv", "chii.in", "www.bgm.tv", "www.bangumi.tv", "www.chii.in"})
_BANGUMI_PLAIN_RE = re.compile(r"^(\d+)$")
_BANGUMI_URL_PATH_RE = re.compile(r"^/subject/(\d+)(?:/|$)", re.IGNORECASE)

_YMGAL_HOSTS = frozenset({"ymgal.games", "www.ymgal.games"})
_YMGAL_PLAIN_RE = re.compile(r"^(?:GA)?(\d+)$", re.IGNORECASE)
_YMGAL_URL_PATH_RE = re.compile(r"^/(?:GA|game/)?(\d+)(?:/|$)", re.IGNORECASE)


def parse_vndb_id(raw: str) -> str:
    """解析 VNDB 条目 ID 或网址，返回形如 'v27448' 的规范 ID；无效返回空串。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    match = _VNDB_PLAIN_RE.fullmatch(text)
    if match:
        num = int(match.group(1))
        return f"v{num}" if num > 0 else ""

    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in {"vndb.org", "www.vndb.org"}:
        return ""
    path_match = _VNDB_URL_PATH_RE.match(parsed.path or "")
    if not path_match:
        return ""
    num = int(path_match.group(1))
    return f"v{num}" if num > 0 else ""


def parse_bangumi_id(raw: str) -> str:
    """解析 Bangumi 条目 ID 或网址（bgm.tv / bangumi.tv / chii.in）；无效返回空串。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    match = _BANGUMI_PLAIN_RE.fullmatch(text)
    if match:
        num = int(match.group(1))
        return str(num) if num > 0 else ""

    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in _BANGUMI_HOSTS:
        return ""
    path_match = _BANGUMI_URL_PATH_RE.match(parsed.path or "")
    if not path_match:
        return ""
    num = int(path_match.group(1))
    return str(num) if num > 0 else ""


def parse_ymgal_id(raw: str) -> str:
    """解析月幕 Galgame 条目 ID 或网址；无效返回空串。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    match = _YMGAL_PLAIN_RE.fullmatch(text)
    if match:
        num = int(match.group(1))
        return str(num) if num > 0 else ""

    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in _YMGAL_HOSTS:
        return ""
    path_match = _YMGAL_URL_PATH_RE.match(parsed.path or "")
    if not path_match:
        return ""
    num = int(path_match.group(1))
    return str(num) if num > 0 else ""


def parse_source_id(source: str, raw: str) -> str:
    """按数据源名称分发 ID/网址解析，未知源或无效输入返回空串。"""
    key = str(source or "").strip().lower()
    if key == "vndb":
        return parse_vndb_id(raw)
    if key == "bangumi":
        return parse_bangumi_id(raw)
    if key == "ymgal":
        return parse_ymgal_id(raw)
    return ""

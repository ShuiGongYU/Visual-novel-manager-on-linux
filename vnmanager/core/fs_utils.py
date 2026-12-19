from __future__ import annotations

import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

NO_POSIX_PERM_FS_TYPES = frozenset({
    "ntfs",
    "ntfs3",
    "fuseblk",
    "exfat",
    "vfat",
    "msdos",
    "cifs",
    "smb3",
})

_OCTAL_ESCAPE_RE = re.compile(r"\\([0-7]{3})")


def _unescape_mountinfo_field(value: str) -> str:
    return _OCTAL_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 8)), value)


def parse_mountinfo(content: str) -> list[tuple[str, str]]:
    """解析 /proc/self/mountinfo 文本为 (mount_point, fstype) 列表。"""
    entries: list[tuple[str, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(" - ", 1)
        if len(parts) != 2:
            continue
        left_fields = parts[0].split()
        right_fields = parts[1].split()
        if len(left_fields) < 5 or not right_fields:
            continue
        mount_point = _unescape_mountinfo_field(left_fields[4])
        fstype = _unescape_mountinfo_field(right_fields[0]).lower()
        if mount_point and fstype:
            entries.append((mount_point, fstype))
    return entries


def _normalize_target_path(path: str | Path) -> str:
    raw = os.fspath(path)
    if not raw:
        return ""
    try:
        return str(Path(raw).resolve())
    except OSError:
        return os.path.normpath(os.path.abspath(raw))


def _match_mount_prefix(target: str, mount_point: str) -> bool:
    if mount_point == "/":
        return target.startswith("/")
    clean_mount = mount_point.rstrip("/")
    return target == clean_mount or target.startswith(clean_mount + "/")


def get_fstype(
    path: str | Path,
    mountinfo_path: str | Path = "/proc/self/mountinfo",
) -> str:
    """按最长挂载点前缀从 mountinfo 获取路径所在文件系统类型，失败返回空字符串。"""
    target = _normalize_target_path(path)
    if not target:
        return ""

    try:
        content = Path(mountinfo_path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.debug("读取 mountinfo 失败 (%s): %s", mountinfo_path, exc)
        return ""

    entries = parse_mountinfo(content)
    if not entries:
        return ""

    best_len = -1
    best_fstype = ""
    for mount_point, fstype in entries:
        if not _match_mount_prefix(target, mount_point):
            continue
        norm_mount = "/" if mount_point == "/" else mount_point.rstrip("/")
        # 相同挂载点出现多次时取后者，以匹配后挂载覆盖层
        if len(norm_mount) >= best_len:
            best_len = len(norm_mount)
            best_fstype = fstype
    return best_fstype


def has_real_permissions(
    path: str | Path,
    mountinfo_path: str | Path = "/proc/self/mountinfo",
) -> bool:
    """判断路径所在文件系统是否支持真实 POSIX 权限位；解析失败保守返回 False。"""
    fstype = get_fstype(path, mountinfo_path=mountinfo_path)
    if not fstype:
        return False
    return fstype.lower() not in NO_POSIX_PERM_FS_TYPES

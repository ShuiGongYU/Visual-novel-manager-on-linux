"""游戏截图的本地目录解析、原子写入、校验与路径安全检查。"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import struct
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from core import config
from core.game_manager import GameManager

logger = logging.getLogger(__name__)

GAME_SCREENSHOTS_SUBDIR = "VN Manager Screenshots"
SCREENSHOT_LOCATIONS = ("app", "game")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_INVALID_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_COLLAPSE_RE = re.compile(r"[\s_]+")
_MAX_PREFIX_LEN = 64


def safe_game_dir_name(game_name: str) -> str:
    """将游戏名转换为安全且不会与其他游戏冲突的目录名。"""
    raw = str(game_name or "")
    cleaned = _INVALID_NAME_RE.sub("_", raw)
    cleaned = _COLLAPSE_RE.sub("_", cleaned).strip(" ._")
    if len(cleaned) > _MAX_PREFIX_LEN:
        cleaned = cleaned[:_MAX_PREFIX_LEN].rstrip(" ._")
    prefix = cleaned or "game"
    digest = hashlib.sha256(raw.encode("utf-8", errors="surrogateescape")).hexdigest()[:8]
    return f"{prefix}-{digest}"


def app_screenshots_dir(game_name: str, base_dir: Path | None = None) -> Path:
    root = Path(base_dir) if base_dir is not None else config.SCREENSHOTS_DIR
    return root / safe_game_dir_name(game_name)


def game_screenshots_dir(game_path: str) -> Path | None:
    raw_path = str(game_path or "").strip()
    if not raw_path:
        return None
    parent = Path(raw_path).parent
    if not parent.is_dir():
        return None
    return parent / GAME_SCREENSHOTS_SUBDIR


def is_dir_writable(directory: Path) -> bool:
    """通过创建并删除临时文件判断目录是否实际可写。"""
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    probe_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(prefix=".vnmanager_probe_", dir=str(directory))
        probe_path = Path(raw_path)
        os.close(fd)
        return True
    except OSError:
        return False
    finally:
        if probe_path is not None:
            try:
                probe_path.unlink(missing_ok=True)
            except OSError:
                pass


def resolve_save_dir(
    game_name: str,
    game_path: str,
    preferred_location: str = "app",
    *,
    base_dir: Path | None = None,
) -> tuple[Path, str, bool]:
    """解析截图保存目录，返回 (目录, 实际位置, 是否发生回退)。"""
    location = preferred_location if preferred_location in SCREENSHOT_LOCATIONS else "app"
    if location == "game":
        candidate = game_screenshots_dir(game_path)
        if candidate is not None and is_dir_writable(candidate):
            return candidate, "game", False
        app_dir = app_screenshots_dir(game_name, base_dir=base_dir)
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir, "app", True

    app_dir = app_screenshots_dir(game_name, base_dir=base_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir, "app", False


def is_valid_png(data: bytes) -> bool:
    """校验字节流是否为结构完整的 PNG 图片。"""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 24:
        return False
    if not data.startswith(PNG_SIGNATURE):
        return False

    offset = 8
    total = len(data)
    saw_ihdr = False
    saw_iend = False
    while offset + 8 <= total:
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = bytes(data[offset + 4 : offset + 8])
        chunk_end = offset + 12 + length
        if chunk_end > total:
            return False
        if not saw_ihdr:
            if chunk_type != b"IHDR" or length != 13:
                return False
            width, height = struct.unpack(">II", data[offset + 8 : offset + 16])
            if width <= 0 or height <= 0:
                return False
            saw_ihdr = True
        elif chunk_type == b"IEND":
            if length != 0:
                return False
            saw_iend = True
            break
        offset = chunk_end

    return saw_ihdr and saw_iend


def unique_screenshot_path(directory: Path, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    candidate = directory / f"{stamp}.png"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stamp}-{counter}.png"
        counter += 1
    return candidate


def save_png_atomic(
    data: bytes,
    directory: Path,
    *,
    now: datetime | None = None,
) -> Path:
    """校验 PNG 后先写入临时文件再原子移动到目标文件名。"""
    if not is_valid_png(data):
        raise ValueError("Captured data is not a valid PNG image.")

    directory.mkdir(parents=True, exist_ok=True)
    temp_path = directory / f".tmp_{uuid.uuid4().hex}.png"
    try:
        with open(temp_path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        target_path = unique_screenshot_path(directory, now=now)
        # 并发下若同名文件刚出现则重试换名
        for _ in range(10):
            if not target_path.exists():
                break
            target_path = unique_screenshot_path(directory, now=now)
        os.replace(temp_path, target_path)
        return target_path
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def is_path_within_dir(target: Path, allowed_dir: Path) -> bool:
    """校验目标真实路径严格位于允许目录内，防止 .. 与符号链接逃逸。"""
    try:
        resolved_root = allowed_dir.resolve(strict=False)
        resolved_target = target.resolve(strict=False)
        if resolved_target == resolved_root:
            return False
        resolved_target.relative_to(resolved_root)
        return True
    except (OSError, ValueError):
        return False


def allowed_screenshot_dirs(
    game_name: str,
    game_path: str,
    *,
    base_dir: Path | None = None,
) -> list[tuple[Path, str]]:
    dirs: list[tuple[Path, str]] = [(app_screenshots_dir(game_name, base_dir=base_dir), "app")]
    game_dir = game_screenshots_dir(game_path)
    if game_dir is not None:
        dirs.append((game_dir, "game"))
    return dirs


def is_allowed_screenshot_file(
    raw_path: str,
    game_name: str,
    game_path: str,
    *,
    base_dir: Path | None = None,
) -> bool:
    """判断路径是否为本游戏截图目录内的普通文件（拒绝目录和外部符号链接）。"""
    if not raw_path:
        return False
    target = Path(raw_path)
    if target.is_symlink() or not target.is_file():
        return False
    return any(
        is_path_within_dir(target, directory)
        for directory, _location in allowed_screenshot_dirs(game_name, game_path, base_dir=base_dir)
    )


def list_screenshots(
    game_name: str,
    game_path: str,
    *,
    base_dir: Path | None = None,
) -> list[dict[str, str]]:
    """同时扫描软件目录与游戏目录，按修改时间倒序返回截图条目。"""
    if not game_name:
        return []

    records: list[tuple[int, str, dict[str, str]]] = []
    for directory, location in allowed_screenshot_dirs(game_name, game_path, base_dir=base_dir):
        if not directory.is_dir():
            continue
        try:
            entries = list(directory.iterdir())
        except OSError as exc:
            logger.warning("读取截图目录失败 '%s': %s", directory, exc)
            continue

        for entry in entries:
            if entry.suffix.lower() != ".png":
                continue
            if entry.is_symlink() or not entry.is_file():
                continue
            if not is_path_within_dir(entry, directory):
                continue
            try:
                stat = entry.stat()
            except OSError:
                continue
            taken_at = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            records.append(
                (
                    stat.st_mtime_ns,
                    entry.name,
                    {
                        "path": str(entry),
                        "name": entry.name,
                        "taken_at": taken_at,
                        "location": location,
                    },
                )
            )

    records.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in records]


def migrate_game_screenshots(
    old_name: str,
    new_name: str,
    *,
    base_dir: Path | None = None,
) -> int:
    """游戏改名后将软件目录中的旧截图迁移到新目录，避免覆盖重名文件。"""
    if not old_name or not new_name or old_name == new_name:
        return 0
    old_dir = app_screenshots_dir(old_name, base_dir=base_dir)
    if not old_dir.is_dir():
        return 0
    new_dir = app_screenshots_dir(new_name, base_dir=base_dir)
    if old_dir.resolve(strict=False) == new_dir.resolve(strict=False):
        return 0

    new_dir.mkdir(parents=True, exist_ok=True)
    moved = 0
    try:
        entries = list(old_dir.iterdir())
    except OSError as exc:
        logger.warning("读取旧截图目录失败 '%s': %s", old_dir, exc)
        return 0

    for entry in entries:
        if not entry.is_file() or entry.is_symlink():
            continue
        target = new_dir / entry.name
        if target.exists():
            stem = entry.stem
            suffix = entry.suffix
            counter = 1
            while target.exists():
                target = new_dir / f"{stem}-{counter}{suffix}"
                counter += 1
        try:
            shutil.move(str(entry), str(target))
            moved += 1
        except OSError as exc:
            logger.warning("迁移截图失败 '%s' -> '%s': %s", entry, target, exc)

    try:
        if not any(old_dir.iterdir()):
            old_dir.rmdir()
    except OSError:
        pass
    return moved


def _handle_game_renamed(old_name: str, new_name: str) -> None:
    migrate_game_screenshots(old_name, new_name)


_rename_subscribed = False


def register_rename_listener() -> None:
    """注册游戏改名时的截图目录迁移监听（幂等）。"""
    global _rename_subscribed
    if _rename_subscribed:
        return
    GameManager.game_renamed.subscribe(_handle_game_renamed)
    _rename_subscribed = True


register_rename_listener()

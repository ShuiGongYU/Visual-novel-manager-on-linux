"""Central operating-system capabilities used by the UI and backends."""
import logging
import os
import re
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

LEGACY_DATA_DIR_NAME = "lvnm"
DATA_DIR_NAME = "vn-manager"
# 存有绝对路径的配置文件
PATH_BEARING_FILES = (
    ".games.json",
    ".prefixes.json",
    ".userconf.json",
    ".ui.config",
    ".gsync_metadata.json",
    "tracking/.last_played.json",
)


class Feature(Enum):
    ADVANCED_SETTINGS = auto()
    EMULATION = auto()
    PREFIXES = auto()
    RUNNERS = auto()
    WINE_CONFIGURATION = auto()
    REGISTRY_MANAGEMENT = auto()
    NETWORK_ISOLATION = auto()
    GAMESCOPE = auto()
    RT_UPSCALER = auto()
    STEAM_SHORTCUTS = auto()
    DESKTOP_SHORTCUTS = auto()
    TIMETRACKING = auto()
    SAVEDATA = auto()
    GDRIVE = auto()

@dataclass(frozen=True)
class PlatformProfile:
    name: str
    features: frozenset[Feature]

    def supports(self, feature: Feature) -> bool:
        return feature in self.features

LINUX_PROFILE = PlatformProfile("linux", frozenset(Feature))

CURRENT_PLATFORM = LINUX_PROFILE

def migrate_data_dir(home: Optional[Path] = None) -> Path:
    """在路径计算前将旧版数据目录 ~/.local/share/lvnm 迁移至 vn-manager。"""
    base_home = Path(home) if home is not None else Path.home()
    share_dir = base_home / ".local" / "share"
    old_dir = share_dir / LEGACY_DATA_DIR_NAME
    new_dir = share_dir / DATA_DIR_NAME

    if not new_dir.exists() and old_dir.exists():
        try:
            share_dir.mkdir(parents=True, exist_ok=True)
            os.rename(old_dir, new_dir)
            logger.info("已将旧数据目录 %s 迁移至 %s", old_dir, new_dir)
        except OSError as exc:
            logger.warning("数据目录迁移失败，继续使用旧目录 %s: %s", old_dir, exc)
            return old_dir
        _rewrite_legacy_paths(new_dir, old_dir)
        # prefix 内部和桌面快捷方式里仍可能有旧绝对路径
        try:
            old_dir.symlink_to(new_dir, target_is_directory=True)
        except OSError as exc:
            logger.warning("无法创建旧数据目录链接 %s: %s", old_dir, exc)
    return new_dir


def _rewrite_legacy_paths(new_dir: Path, old_dir: Path) -> None:
    pattern = re.compile(re.escape(str(old_dir)) + r"(?![\w.-])")
    for name in PATH_BEARING_FILES:
        path = new_dir / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            updated = pattern.sub(str(new_dir), text)
            if updated == text:
                continue
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(updated, encoding="utf-8")
            os.replace(tmp, path)
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("更新 %s 中的旧路径失败: %s", path, exc)


def get_data_dir() -> Path:
    """返回可写的数据目录路径，必要时先执行旧目录迁移。"""
    return migrate_data_dir()


def get_cache_dir(home: Optional[Path] = None) -> Path:
    """返回 XDG 缓存目录（可随时重建的派生缓存）。"""
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache and Path(xdg_cache).is_absolute():
        return Path(xdg_cache) / DATA_DIR_NAME
    base_home = Path(home) if home is not None else Path.home()
    return base_home / ".cache" / DATA_DIR_NAME

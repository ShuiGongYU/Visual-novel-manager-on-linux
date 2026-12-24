from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

from core import config
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

FAVORITES_ID = "favorites"
BUILTIN_FAVORITES_NAME_EN = "Favorite Games"
BUILTIN_FAVORITES_NAME_ZH = "我喜欢的游戏"
BUILTIN_FAVORITES_NAMES = (BUILTIN_FAVORITES_NAME_EN, BUILTIN_FAVORITES_NAME_ZH)
_BUILTIN_FAVORITES_FOLDED = frozenset(name.casefold() for name in BUILTIN_FAVORITES_NAMES)

MAX_FOLDER_NAME_LENGTH = 64
MAX_FOLDER_DESCRIPTION_LENGTH = 500
SUPPORTED_COVER_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"})


def _dedupe_str_list(raw: Any) -> list[str]:
    """将任意值规范化为去重保序的非空字符串列表。"""
    if not isinstance(raw, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def is_builtin_favorites_name(name: str) -> bool:
    """判断名称是否与内置收藏夹中英文名称冲突。"""
    if not isinstance(name, str):
        return False
    return name.strip().casefold() in _BUILTIN_FAVORITES_FOLDED


class FolderError(ValueError):
    """带错误码的收藏夹校验异常，供视图层本地化展示。"""

    def __init__(self, code: str, message: str, **params: Any) -> None:
        super().__init__(message)
        self.code = code
        self.params = params


class FolderCopyError(RuntimeError):
    """带错误码的收藏夹封面复制异常。"""

    def __init__(self, code: str, message: str, **params: Any) -> None:
        super().__init__(message)
        self.code = code
        self.params = params


class FolderManager:
    """用户自定义游戏文件夹管理器（单层结构，可多归属，通过 SettingsManager 持久化）。"""

    def __init__(self, settings: Optional[SettingsManager] = None) -> None:
        self._explicit_settings = settings

    @property
    def _settings(self) -> SettingsManager:
        return self._explicit_settings if self._explicit_settings is not None else SettingsManager()

    @staticmethod
    def _validate_name(name: str) -> str:
        clean = (name or "").strip() if isinstance(name, str) else ""
        if not clean:
            raise FolderError("empty_name", "Folder name cannot be empty")
        if len(clean) > MAX_FOLDER_NAME_LENGTH:
            raise FolderError(
                "name_too_long",
                f"Folder name exceeds {MAX_FOLDER_NAME_LENGTH} characters",
                max_length=MAX_FOLDER_NAME_LENGTH,
            )
        return clean

    @staticmethod
    def _validate_description(description: str) -> str:
        if not isinstance(description, str):
            raise FolderError("invalid_description", "Description must be a string")
        clean = description.strip()
        if len(clean) > MAX_FOLDER_DESCRIPTION_LENGTH:
            raise FolderError(
                "description_too_long",
                f"Description exceeds {MAX_FOLDER_DESCRIPTION_LENGTH} characters",
                max_length=MAX_FOLDER_DESCRIPTION_LENGTH,
            )
        return clean

    @staticmethod
    def _normalize_str_field(value: Any, max_length: int = 0) -> str:
        if not isinstance(value, str):
            return ""
        clean = value.strip()
        if max_length > 0 and len(clean) > max_length:
            return clean[:max_length]
        return clean

    @staticmethod
    def _safe_cover_path(filename: str) -> Optional[Path]:
        """仅允许解析收藏夹封面专用目录内的文件名，防止路径穿越。"""
        if not isinstance(filename, str):
            return None
        clean = filename.strip()
        if not clean or "/" in clean or "\\" in clean or ".." in clean:
            return None
        if Path(clean).name != clean:
            return None
        try:
            base = config.COLLECTION_COVERS_DIR.resolve()
            target = (base / clean).resolve()
        except OSError:
            return None
        if target.parent != base:
            return None
        return target

    @classmethod
    def resolve_cover_path(cls, filename: str) -> Optional[Path]:
        """返回有效的自定义封面绝对路径；不存在或不安全时返回 None。"""
        target = cls._safe_cover_path(filename)
        if target is None or not target.is_file():
            return None
        return target

    @classmethod
    def _delete_cover_file(cls, filename: str) -> bool:
        target = cls._safe_cover_path(filename)
        if target is None or not target.is_file():
            return False
        try:
            target.unlink()
            return True
        except OSError as exc:
            logger.warning("清理收藏夹封面失败 '%s': %s", filename, exc)
            return False

    @staticmethod
    def _copy_folder(folder: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": folder["id"],
            "name": folder["name"],
            "description": folder["description"],
            "cover": folder["cover"],
            "games": list(folder["games"]),
        }

    def _load_folders(self) -> list[dict[str, Any]]:
        raw = self._settings.get(config.USER_CONF_GAME_FOLDERS, [])
        if raw is None:
            return []
        if not isinstance(raw, list):
            logger.warning("game_folders 配置格式异常（预期 list），已回退为空列表")
            return []

        folders: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                logger.warning("跳过损坏的文件夹记录（索引 %d 非字典）", idx)
                continue
            raw_id = item.get("id")
            raw_name = item.get("name")
            if not isinstance(raw_id, str) or not raw_id.strip():
                logger.warning("跳过损坏的文件夹记录（索引 %d 缺少有效 id）", idx)
                continue
            if not isinstance(raw_name, str) or not raw_name.strip():
                logger.warning("跳过损坏的文件夹记录（索引 %d 缺少有效 name）", idx)
                continue

            fid = raw_id.strip()
            fname = raw_name.strip()
            if fid in seen_ids or fname in seen_names:
                logger.warning("跳过重复文件夹记录 id='%s' name='%s'", fid, fname)
                continue

            raw_games = item.get("games", [])
            if not isinstance(raw_games, list):
                logger.warning("文件夹 '%s' 的 games 字段异常，已重置为空列表", fname)
                games: list[str] = []
            else:
                games = _dedupe_str_list(raw_games)

            description = self._normalize_str_field(
                item.get("description", ""),
                MAX_FOLDER_DESCRIPTION_LENGTH,
            )
            cover = self._normalize_str_field(item.get("cover", ""))

            seen_ids.add(fid)
            seen_names.add(fname)
            folders.append(
                {
                    "id": fid,
                    "name": fname,
                    "description": description,
                    "cover": cover,
                    "games": games,
                }
            )
        return folders

    def _save_folders(self, folders: list[dict[str, Any]]) -> None:
        self._settings.set(config.USER_CONF_GAME_FOLDERS, folders)

    def ensure_favorites(self) -> dict[str, Any]:
        """确保内置收藏夹存在并位于首位；幂等，无变化不写盘。"""
        folders = self._load_folders()
        fav_idx = next((i for i, f in enumerate(folders) if f["id"] == FAVORITES_ID), -1)
        if fav_idx == 0:
            return self._copy_folder(folders[0])
        if fav_idx > 0:
            fav = folders.pop(fav_idx)
            folders.insert(0, fav)
            self._save_folders(folders)
            return self._copy_folder(fav)

        match_idx = next(
            (i for i, f in enumerate(folders) if is_builtin_favorites_name(f["name"])),
            -1,
        )
        if match_idx >= 0:
            fav = folders.pop(match_idx)
            fav["id"] = FAVORITES_ID
            folders.insert(0, fav)
            self._save_folders(folders)
            return self._copy_folder(fav)

        fav = {
            "id": FAVORITES_ID,
            "name": BUILTIN_FAVORITES_NAME_EN,
            "description": "",
            "cover": "",
            "games": [],
        }
        folders.insert(0, fav)
        self._save_folders(folders)
        return self._copy_folder(fav)

    def list_folders(self) -> list[dict[str, Any]]:
        return [self._copy_folder(f) for f in self._load_folders()]

    def create(self, name: str, description: str = "") -> dict[str, Any]:
        clean = self._validate_name(name)
        if is_builtin_favorites_name(clean):
            raise FolderError("reserved_name", f"Folder name '{clean}' is reserved", name=clean)
        clean_desc = self._validate_description(description) if description else ""
        folders = self._load_folders()
        if any(f["name"] == clean for f in folders):
            raise FolderError("duplicate_name", f"Folder '{clean}' already exists", name=clean)

        existing_ids = {f["id"] for f in folders}
        folder_id = uuid.uuid4().hex[:12]
        while folder_id in existing_ids or folder_id == FAVORITES_ID:
            folder_id = uuid.uuid4().hex[:12]

        entry = {
            "id": folder_id,
            "name": clean,
            "description": clean_desc,
            "cover": "",
            "games": [],
        }
        folders.append(entry)
        self._save_folders(folders)
        return self._copy_folder(entry)

    def update_details(
        self,
        folder_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> dict[str, Any]:
        """更新收藏夹的名称和/或简介；内置项不允许改名。"""
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            raise FolderError("not_found", f"Folder '{folder_id}' not found")

        changed = False
        if name is not None:
            if folder_id == FAVORITES_ID:
                if name.strip() != target["name"]:
                    raise FolderError("builtin_rename", "Cannot rename built-in collection")
            else:
                clean_name = self._validate_name(name)
                if target["name"] != clean_name and is_builtin_favorites_name(clean_name):
                    raise FolderError(
                        "reserved_name",
                        f"Folder name '{clean_name}' is reserved",
                        name=clean_name,
                    )
                if any(f["id"] != folder_id and f["name"] == clean_name for f in folders):
                    raise FolderError(
                        "duplicate_name",
                        f"Folder '{clean_name}' already exists",
                        name=clean_name,
                    )
                if target["name"] != clean_name:
                    target["name"] = clean_name
                    changed = True

        if description is not None:
            clean_desc = self._validate_description(description)
            if target["description"] != clean_desc:
                target["description"] = clean_desc
                changed = True

        if changed:
            self._save_folders(folders)
        return self._copy_folder(target)

    def set_cover(self, folder_id: str, source_path: str | Path) -> str:
        """校验本地图片并复制到专用目录，保存后删除旧封面；失败时保持原封面不变。"""
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            raise FolderError("not_found", f"Folder '{folder_id}' not found")

        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            logger.warning("设置收藏夹封面失败：文件不存在 '%s'", src)
            raise FolderError("cover_missing", f"Cover file does not exist: {src}", path=str(src))
        suffix = src.suffix.lower()
        if suffix not in SUPPORTED_COVER_EXTENSIONS:
            logger.warning("设置收藏夹封面失败：不支持的图片格式 '%s'", suffix)
            raise FolderError(
                "cover_unsupported",
                f"Unsupported cover image format: {suffix}",
                ext=suffix,
            )

        covers_dir = config.COLLECTION_COVERS_DIR
        new_name = f"{folder_id}_{uuid.uuid4().hex[:10]}{suffix}"
        dst = self._safe_cover_path(new_name)
        if dst is None:
            logger.error("生成的封面文件名非法: '%s'", new_name)
            raise FolderCopyError("cover_copy_failed", "Failed to generate valid cover path", error="invalid path")

        try:
            covers_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        except OSError as exc:
            logger.error("复制收藏夹封面失败 '%s' -> '%s': %s", src, dst, exc)
            if dst.exists():
                try:
                    dst.unlink()
                except OSError:
                    pass
            raise FolderCopyError(
                "cover_copy_failed",
                f"Failed to copy cover image: {exc}",
                error=str(exc),
            ) from exc

        old_cover = target["cover"]
        target["cover"] = new_name
        try:
            self._save_folders(folders)
        except Exception:
            self._delete_cover_file(new_name)
            raise

        if old_cover and old_cover != new_name:
            self._delete_cover_file(old_cover)
        return new_name

    def clear_cover(self, folder_id: str) -> bool:
        """清除收藏夹自定义封面并删除对应图片文件。"""
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            return False
        old_cover = target["cover"]
        if not old_cover:
            return False
        target["cover"] = ""
        self._save_folders(folders)
        self._delete_cover_file(old_cover)
        return True

    def delete(self, folder_id: str) -> bool:
        if folder_id == FAVORITES_ID:
            logger.warning("不允许删除内置收藏夹")
            return False
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            return False
        next_folders = [f for f in folders if f["id"] != folder_id]
        self._save_folders(next_folders)
        if target["cover"]:
            self._delete_cover_file(target["cover"])
        return True

    def add_game(self, folder_id: str, game_name: str) -> bool:
        if not isinstance(game_name, str) or not game_name:
            return False
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            raise ValueError(f"Folder '{folder_id}' not found")
        if game_name in target["games"]:
            return False
        target["games"].append(game_name)
        self._save_folders(folders)
        return True

    def remove_game(self, folder_id: str, game_name: str) -> bool:
        if not isinstance(game_name, str) or not game_name:
            return False
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            return False
        if game_name not in target["games"]:
            return False
        target["games"] = [g for g in target["games"] if g != game_name]
        self._save_folders(folders)
        return True

    def set_games(self, folder_id: str, game_names: list[str]) -> bool:
        if not isinstance(folder_id, str) or not folder_id:
            return False
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            return False
        cleaned = _dedupe_str_list(game_names)
        if target["games"] == cleaned:
            return True
        target["games"] = cleaned
        self._save_folders(folders)
        return True

    def reorder_games(self, folder_id: str, ordered_games: list[str]) -> bool:
        """调整收藏夹内游戏顺序，未列出的已有成员保留在末尾。"""
        if not isinstance(folder_id, str) or not folder_id:
            return False
        if not isinstance(ordered_games, list):
            return False
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            return False
        current = target["games"]
        if len(current) <= 1:
            return False
        existing = set(current)
        reordered: list[str] = []
        seen: set[str] = set()
        for name in ordered_games:
            if isinstance(name, str) and name in existing and name not in seen:
                seen.add(name)
                reordered.append(name)
        for name in current:
            if name not in seen:
                reordered.append(name)
        if reordered == current:
            return False
        target["games"] = reordered
        self._save_folders(folders)
        return True

    def move(self, folder_id: str, offset: int) -> bool:
        if not isinstance(folder_id, str) or not folder_id or offset == 0:
            return False
        if folder_id == FAVORITES_ID:
            return False
        folders = self._load_folders()
        idx = next((i for i, f in enumerate(folders) if f["id"] == folder_id), -1)
        if idx < 0:
            return False
        min_idx = 1 if folders and folders[0]["id"] == FAVORITES_ID else 0
        new_idx = idx + int(offset)
        if new_idx < min_idx or new_idx >= len(folders):
            return False
        folders[idx], folders[new_idx] = folders[new_idx], folders[idx]
        self._save_folders(folders)
        return True

    def folders_of(self, game_name: str) -> list[str]:
        if not isinstance(game_name, str) or not game_name:
            return []
        return [f["id"] for f in self._load_folders() if game_name in f["games"]]

    def on_game_renamed(self, old_name: str, new_name: str) -> bool:
        if not old_name or not new_name or old_name == new_name:
            return False
        folders = self._load_folders()
        changed = False
        for folder in folders:
            games = folder["games"]
            if old_name not in games:
                continue
            updated: list[str] = []
            seen: set[str] = set()
            for g in games:
                mapped = new_name if g == old_name else g
                if mapped not in seen:
                    seen.add(mapped)
                    updated.append(mapped)
            folder["games"] = updated
            changed = True
        if changed:
            self._save_folders(folders)
        return changed

    def on_game_deleted(self, game_name: str) -> bool:
        if not game_name:
            return False
        folders = self._load_folders()
        changed = False
        for folder in folders:
            if game_name in folder["games"]:
                folder["games"] = [g for g in folder["games"] if g != game_name]
                changed = True
        if changed:
            self._save_folders(folders)
        return changed


def _handle_game_renamed(old_name: str, new_name: str) -> None:
    FolderManager().on_game_renamed(old_name, new_name)


def _handle_game_deleted(game_name: str) -> None:
    FolderManager().on_game_deleted(game_name)


def register_game_event_handlers() -> None:
    """将文件夹成员同步回调挂接到 GameManager 核心事件。"""
    from core.game_manager import GameManager

    GameManager.game_renamed.subscribe(_handle_game_renamed)
    GameManager.game_deleted.subscribe(_handle_game_deleted)


register_game_event_handlers()

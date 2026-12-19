from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

from core import config
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

MAX_FOLDER_NAME_LENGTH = 64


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
            raise ValueError("Folder name cannot be empty")
        if len(clean) > MAX_FOLDER_NAME_LENGTH:
            raise ValueError(f"Folder name exceeds {MAX_FOLDER_NAME_LENGTH} characters")
        return clean

    @staticmethod
    def _copy_folder(folder: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": folder["id"],
            "name": folder["name"],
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

            seen_ids.add(fid)
            seen_names.add(fname)
            folders.append({"id": fid, "name": fname, "games": games})
        return folders

    def _save_folders(self, folders: list[dict[str, Any]]) -> None:
        self._settings.set(config.USER_CONF_GAME_FOLDERS, folders)

    def list_folders(self) -> list[dict[str, Any]]:
        return [self._copy_folder(f) for f in self._load_folders()]

    def create(self, name: str) -> dict[str, Any]:
        clean = self._validate_name(name)
        folders = self._load_folders()
        if any(f["name"] == clean for f in folders):
            raise ValueError(f"Folder '{clean}' already exists")

        existing_ids = {f["id"] for f in folders}
        folder_id = uuid.uuid4().hex[:12]
        while folder_id in existing_ids:
            folder_id = uuid.uuid4().hex[:12]

        entry = {"id": folder_id, "name": clean, "games": []}
        folders.append(entry)
        self._save_folders(folders)
        return self._copy_folder(entry)

    def rename(self, folder_id: str, new_name: str) -> dict[str, Any]:
        clean = self._validate_name(new_name)
        folders = self._load_folders()
        target = next((f for f in folders if f["id"] == folder_id), None)
        if target is None:
            raise ValueError(f"Folder '{folder_id}' not found")
        if any(f["id"] != folder_id and f["name"] == clean for f in folders):
            raise ValueError(f"Folder '{clean}' already exists")
        if target["name"] == clean:
            return self._copy_folder(target)

        target["name"] = clean
        self._save_folders(folders)
        return self._copy_folder(target)

    def delete(self, folder_id: str) -> bool:
        folders = self._load_folders()
        next_folders = [f for f in folders if f["id"] != folder_id]
        if len(next_folders) == len(folders):
            return False
        self._save_folders(next_folders)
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

    def move(self, folder_id: str, offset: int) -> bool:
        if not isinstance(folder_id, str) or not folder_id or offset == 0:
            return False
        folders = self._load_folders()
        idx = next((i for i, f in enumerate(folders) if f["id"] == folder_id), -1)
        if idx < 0:
            return False
        new_idx = idx + int(offset)
        if new_idx < 0 or new_idx >= len(folders):
            return False
        folders[idx], folders[new_idx] = folders[new_idx], folders[idx]
        self._save_folders(folders)
        return True

    def reorder(self, ordered_ids: list[str]) -> bool:
        if not isinstance(ordered_ids, list) or not ordered_ids:
            return False
        folders = self._load_folders()
        if len(folders) <= 1:
            return False
        by_id = {f["id"]: f for f in folders}
        reordered: list[dict[str, Any]] = []
        seen: set[str] = set()
        for fid in ordered_ids:
            if isinstance(fid, str) and fid in by_id and fid not in seen:
                seen.add(fid)
                reordered.append(by_id[fid])
        if not reordered:
            return False
        for folder in folders:
            if folder["id"] not in seen:
                reordered.append(folder)
        if [f["id"] for f in reordered] == [f["id"] for f in folders]:
            return False
        self._save_folders(reordered)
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

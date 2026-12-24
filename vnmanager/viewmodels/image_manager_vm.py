import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QImageReader

from core.game_manager import GameManager
from core.model.game_card import GameCard
from core.steamgrid_manager import SteamGridDbManager
from core.system_utils import SystemUtils
from services.workers.steamgrid_workers import SteamGridDbImagesWorker
from services.workers.vndb_workers import VndbReleaseImagesWorker
from viewmodels.language_manager import LanguageManager
from viewmodels.name_suggestions import NameSuggestionProvider

logger = logging.getLogger(__name__)


class ImageManagerModel(QObject):
    """图片管理二级面板视图模型，持有多源图片搜索 worker、预览状态与显式保存逻辑。"""

    vndbImagesChanged = Signal()
    sgdbImagesChanged = Signal()
    vndbStatusChanged = Signal()
    sgdbStatusChanged = Signal()
    previewsChanged = Signal()
    queriesChanged = Signal()

    errorOccurred = Signal(str, str)
    saved = Signal(str)

    def __init__(
        self,
        *,
        card_getter: Optional[Callable[[], Optional[GameCard]]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._card_getter = card_getter
        self._current_game: Optional[GameCard] = None

        self._vndb_suggestions = NameSuggestionProvider(source="vndb", parent=self)
        self._sgdb_suggestions = NameSuggestionProvider(source="sgdb", parent=self)
        self._sgdb_suggestions.apiKeyMissing.connect(self._on_sgdb_api_key_missing)

        self._selected_vndb_id = ""
        self._sgdb_game_id: Any = None
        self._vndb_query = ""
        self._sgdb_query = ""

        self._candidates: dict[str, dict[str, Any]] = {}
        self._visible_keys: dict[str, list[str]] = {"vndb": [], "sgdb": []}
        self._roles: dict[str, int] = {}
        self._changed_roles: set[int] = set()

        self._vndb_images: list[dict[str, Any]] = []
        self._sgdb_images: list[dict[str, Any]] = []
        self._vndb_status_key = ""
        self._sgdb_status_key = ""
        self._vndb_status = ""
        self._sgdb_status = ""

        self._image_workers: list[Any] = []
        self._retired_workers: set[Any] = set()
        self._active_vndb_worker: Optional[Any] = None
        self._active_sgdb_worker: Optional[Any] = None
        LanguageManager.get_instance().languageChanged.connect(self._retranslate_status)

    def _status_text_for(self, source: str, key: str) -> str:
        if key == "prompt":
            return (
                self._tr("Search VNDB releases")
                if source == "vndb"
                else self._tr("Search SteamGridDB games")
            )
        if key == "loading":
            return self._tr("Fetching images...")
        if key == "empty":
            return self._tr("No images found.")
        return ""

    def _set_source_status(self, source: str, key: str) -> None:
        text = self._status_text_for(source, key)
        if source == "vndb":
            self._vndb_status_key = key
            self._set_vndb_status(text)
        else:
            self._sgdb_status_key = key
            self._set_sgdb_status(text)

    def _retranslate_status(self) -> None:
        if self._vndb_status_key:
            self._set_vndb_status(self._status_text_for("vndb", self._vndb_status_key))
        if self._sgdb_status_key:
            self._set_sgdb_status(self._status_text_for("sgdb", self._sgdb_status_key))

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ImageManagerModel", text)

    def _on_sgdb_api_key_missing(self) -> None:
        self.errorOccurred.emit(
            self._tr("No API Key"),
            self._tr("No SteamGridDB API key is set.\n\nPlease add your key in Settings."),
        )

    def get_vndb_suggestions(self) -> NameSuggestionProvider:
        return self._vndb_suggestions

    vndbSuggestions = Property(QObject, get_vndb_suggestions, constant=True)

    def get_sgdb_suggestions(self) -> NameSuggestionProvider:
        return self._sgdb_suggestions

    sgdbSuggestions = Property(QObject, get_sgdb_suggestions, constant=True)

    def get_vndb_query(self) -> str:
        return self._vndb_query

    def set_vndb_query(self, value: str) -> None:
        val = value or ""
        if val == self._vndb_query:
            return
        self._vndb_query = val
        self.queriesChanged.emit()

    vndbQuery = Property(str, get_vndb_query, set_vndb_query, notify=queriesChanged)

    def get_sgdb_query(self) -> str:
        return self._sgdb_query

    def set_sgdb_query(self, value: str) -> None:
        val = value or ""
        if val == self._sgdb_query:
            return
        self._sgdb_query = val
        self.queriesChanged.emit()

    sgdbQuery = Property(str, get_sgdb_query, set_sgdb_query, notify=queriesChanged)

    def get_vndb_images(self) -> list[dict[str, Any]]:
        return list(self._vndb_images)

    vndbImages = Property("QVariantList", get_vndb_images, notify=vndbImagesChanged)

    def get_sgdb_images(self) -> list[dict[str, Any]]:
        return list(self._sgdb_images)

    sgdbImages = Property("QVariantList", get_sgdb_images, notify=sgdbImagesChanged)

    def get_vndb_status(self) -> str:
        return self._vndb_status

    def _set_vndb_status(self, text: str) -> None:
        val = text or ""
        if val == self._vndb_status:
            return
        self._vndb_status = val
        self.vndbStatusChanged.emit()

    vndbStatus = Property(str, get_vndb_status, notify=vndbStatusChanged)

    def get_sgdb_status(self) -> str:
        return self._sgdb_status

    def _set_sgdb_status(self, text: str) -> None:
        val = text or ""
        if val == self._sgdb_status:
            return
        self._sgdb_status = val
        self.sgdbStatusChanged.emit()

    sgdbStatus = Property(str, get_sgdb_status, notify=sgdbStatusChanged)

    def _preview_path_for_role(self, role: int, fallback: str) -> str:
        selected = self._selected_image(role)
        if selected:
            path = str(selected.get("local_path") or "")
        elif role in self._changed_roles:
            path = ""
        else:
            path = fallback or ""
        if path and self._is_readable_image(path):
            return QUrl.fromLocalFile(path).toString()
        return ""

    def get_cover_preview_url(self) -> str:
        if self._current_game is None:
            return ""
        return self._preview_path_for_role(1, self._current_game.cover_path)

    coverPreviewUrl = Property(str, get_cover_preview_url, notify=previewsChanged)

    def get_layout_preview_url(self) -> str:
        if self._current_game is None:
            return ""
        return self._preview_path_for_role(2, self._current_game.layout_path)

    layoutPreviewUrl = Property(str, get_layout_preview_url, notify=previewsChanged)

    @staticmethod
    def _is_readable_image(path: str) -> bool:
        if not path:
            return False
        reader = QImageReader(path)
        return reader.canRead()

    def _cancel_all_workers(self) -> None:
        for worker in self._image_workers:
            if hasattr(worker, "cancel"):
                worker.cancel()
            self._retired_workers.add(worker)
        self._image_workers.clear()
        self._active_vndb_worker = None
        self._active_sgdb_worker = None

    @Slot()
    def open(self, card: Optional[GameCard] = None) -> None:
        """以当前游戏状态初始化图片管理面板。"""
        self._cancel_all_workers()
        self._vndb_suggestions.clear()
        self._sgdb_suggestions.clear()

        target_card = card if card is not None else (self._card_getter() if self._card_getter else None)
        self._current_game = target_card

        self._selected_vndb_id = target_card.vndb if target_card is not None else ""
        self._sgdb_game_id = None
        self._candidates.clear()
        self._visible_keys = {"vndb": [], "sgdb": []}
        self._roles.clear()
        self._changed_roles.clear()
        self._vndb_images = []
        self._sgdb_images = []

        default_query = target_card.name if target_card is not None else ""
        self._vndb_query = default_query
        self._sgdb_query = default_query
        self.queriesChanged.emit()

        self._set_source_status("vndb", "prompt")
        self._set_source_status("sgdb", "prompt")
        self.vndbImagesChanged.emit()
        self.sgdbImagesChanged.emit()
        self.previewsChanged.emit()

    @Slot()
    def close(self) -> None:
        """退出图片管理面板并取消所有未完成后台任务。"""
        self._cancel_all_workers()
        self._vndb_suggestions.clear()
        self._sgdb_suggestions.clear()

    @Slot(int)
    def selectVndbSuggestion(self, index: int) -> None:
        results = self._vndb_suggestions.get_results()
        if index < 0 or index >= len(results):
            return
        vn_data = dict(results[index].get("data") or {})
        game_id = vn_data.get("id")
        if not game_id:
            return
        self._vndb_query = str(vn_data.get("title") or results[index].get("title") or "")
        self.queriesChanged.emit()
        self._vndb_suggestions.clear()

        self._selected_vndb_id = game_id
        self._set_source_status("vndb", "loading")
        main_cover = (vn_data.get("image") or {}).get("url")

        if self._active_vndb_worker is not None and hasattr(self._active_vndb_worker, "cancel"):
            self._active_vndb_worker.cancel()

        worker = VndbReleaseImagesWorker(game_id, main_cover)
        self._active_vndb_worker = worker
        self._image_workers.append(worker)
        worker.images_ready.connect(
            lambda paths, gid=game_id, w=worker: self._on_vndb_images_ready(w, gid, paths)
        )
        worker.finished.connect(lambda w=worker: self._retire_cleanup(w))
        worker.start()

    @Slot(int)
    def selectSgdbSuggestion(self, index: int) -> None:
        results = self._sgdb_suggestions.get_results()
        if index < 0 or index >= len(results):
            return
        game_data = dict(results[index].get("data") or {})
        game_id = game_data.get("id")
        if game_id is None:
            return
        game_name = str(game_data.get("name") or results[index].get("title") or "")
        self._sgdb_query = game_name
        self.queriesChanged.emit()
        self._sgdb_suggestions.clear()

        self._sgdb_game_id = game_id
        self._set_source_status("sgdb", "loading")

        if self._active_sgdb_worker is not None and hasattr(self._active_sgdb_worker, "cancel"):
            self._active_sgdb_worker.cancel()

        api_key = SteamGridDbManager._get_api_key()
        worker = SteamGridDbImagesWorker(game_id, game_name, api_key)
        self._active_sgdb_worker = worker
        self._image_workers.append(worker)
        worker.images_ready.connect(
            lambda grids, heroes, gid=game_id, w=worker: self._on_sgdb_images_ready(
                w, gid, grids, heroes
            )
        )
        worker.finished.connect(lambda w=worker: self._retire_cleanup(w))
        worker.start()

    def _retire_cleanup(self, worker: Any) -> None:
        self._retired_workers.discard(worker)
        if worker in self._image_workers:
            self._image_workers.remove(worker)

    def _on_vndb_images_ready(self, worker: Any, game_id: Any, image_paths: list) -> None:
        if worker is not self._active_vndb_worker or game_id != self._selected_vndb_id:
            return
        images = []
        for item in image_paths or []:
            path = str(item.get("local_path") or "")
            if self._is_readable_image(path):
                images.append(
                    {
                        "key": f"vndb:{path}",
                        "source": "vndb",
                        "local_path": path,
                        "source_url": str(item.get("url") or ""),
                        "game_id": game_id,
                        "meta": "",
                    }
                )
        self._set_gallery("vndb", images)

    def _on_sgdb_images_ready(
        self, worker: Any, game_id: Any, grids: list, heroes: list
    ) -> None:
        if worker is not self._active_sgdb_worker or game_id != self._sgdb_game_id:
            return
        images = []
        for item in list(grids or []) + list(heroes or []):
            path = str(item.get("local_path") or "")
            if self._is_readable_image(path):
                meta = f'{item.get("style") or ""} · {item.get("author") or ""}'.strip(" ·")
                full_url = str(item.get("full_url") or "")
                images.append(
                    {
                        "key": f"sgdb:{full_url or path}",
                        "source": "sgdb",
                        "local_path": path,
                        "source_url": full_url,
                        "game_id": game_id,
                        "meta": meta,
                        "item": dict(item),
                    }
                )
        self._set_gallery("sgdb", images)

    def _saved_role(self, image: dict[str, Any]) -> int:
        if self._current_game is None:
            return 0
        source_url = image.get("source_url", "")
        path = image.get("local_path", "")
        if (source_url and source_url == self._current_game.cover_source_url) or (
            SystemUtils.are_files_identical(path, self._current_game.cover_path)
        ):
            return 1
        if (source_url and source_url == self._current_game.layout_source_url) or (
            SystemUtils.are_files_identical(path, self._current_game.layout_path)
        ):
            return 2
        return 0

    def _set_gallery(self, source: str, images: list[dict[str, Any]]) -> None:
        self._visible_keys[source] = [img["key"] for img in images]
        for image in images:
            key = image["key"]
            self._candidates[key] = image
            self._roles.setdefault(key, 0)
            role = self._saved_role(image)
            if role and role not in self._changed_roles:
                for other_key, other_role in list(self._roles.items()):
                    if other_role == role:
                        self._roles[other_key] = 0
                self._roles[key] = role

        self._set_source_status(source, "" if images else "empty")

        self._rebuild_visible_models()
        self.previewsChanged.emit()

    def _rebuild_visible_models(self) -> None:
        def _build(keys: list[str]) -> list[dict[str, Any]]:
            entries: list[dict[str, Any]] = []
            for key in keys:
                img = self._candidates.get(key)
                if img is None:
                    continue
                entries.append(
                    {
                        "key": key,
                        "thumbUrl": QUrl.fromLocalFile(img["local_path"]).toString(),
                        "meta": img.get("meta", ""),
                        "role": int(self._roles.get(key, 0)),
                    }
                )
            return entries

        self._vndb_images = _build(self._visible_keys["vndb"])
        self._sgdb_images = _build(self._visible_keys["sgdb"])
        self.vndbImagesChanged.emit()
        self.sgdbImagesChanged.emit()

    @Slot(str, int)
    def setRole(self, key: str, role: int) -> None:
        if key not in self._candidates or role not in (0, 1, 2):
            return
        old_role = self._roles.get(key, 0)
        if old_role == role:
            return
        if old_role:
            self._changed_roles.add(old_role)
        if role:
            self._changed_roles.add(role)
            for other_key, other_role in list(self._roles.items()):
                if other_key != key and other_role == role:
                    self._roles[other_key] = 0
        self._roles[key] = role
        self._rebuild_visible_models()
        self.previewsChanged.emit()

    @Slot(int)
    def clearRole(self, role: int) -> None:
        if role not in (1, 2):
            return
        self._changed_roles.add(role)
        for key, current_role in list(self._roles.items()):
            if current_role == role:
                self._roles[key] = 0
        self._rebuild_visible_models()
        self.previewsChanged.emit()

    @Slot()
    def clearAll(self) -> None:
        self.clearRole(1)
        self.clearRole(2)

    def _selected_image(self, role: int) -> Optional[dict[str, Any]]:
        for key, value in self._roles.items():
            if value == role:
                return self._candidates.get(key)
        return None

    @staticmethod
    def _save_candidate(image: dict[str, Any], role: int) -> str:
        role_name = "vertical" if role == 1 else "horizontal"
        if image["source"] == "vndb":
            return SystemUtils.save_image_to_covers(image["local_path"], image["game_id"], role_name)
        item = image["item"]
        game_id = f'sgdb{image["game_id"]}'
        full_url = item.get("full_url", "")
        saved = (
            SteamGridDbManager.download_full_image(full_url, game_id, role_name)
            if full_url
            else ""
        )
        return saved or SystemUtils.save_image_to_covers(image["local_path"], game_id, role_name)

    @Slot(result=bool)
    def save(self) -> bool:
        """保存已修改的封面/横图角色；原图下载失败时报错并停留在面板。"""
        if self._current_game is None:
            return False

        updates: dict[str, Any] = {}
        for role, path_field, url_field in (
            (1, "cover_path", "cover_source_url"),
            (2, "layout_path", "layout_source_url"),
        ):
            if role not in self._changed_roles:
                continue
            image = self._selected_image(role)
            if image:
                saved = self._save_candidate(image, role)
                if not saved:
                    self.errorOccurred.emit(
                        self._tr("Image not saved"),
                        self._tr("Could not save the selected image. Please try again."),
                    )
                    return False
                updates[path_field] = saved
                updates[url_field] = image["source_url"]
            else:
                updates[path_field] = ""
                updates[url_field] = ""

        if updates:
            # 封面已锁定时，游戏编辑器内手动换封面同步更新锁定值
            if "cover_path" in updates and "cover" in self._current_game.meta_locks:
                next_locks = dict(self._current_game.meta_locks)
                next_locks["cover"] = updates["cover_path"]
                updates["meta_locks"] = next_locks
            try:
                GameManager.update_game(self._current_game.name, updates)
            except RuntimeError as exc:
                self.errorOccurred.emit(self._tr("Image not saved"), str(exc))
                return False
            for field, value in updates.items():
                setattr(self._current_game, field, value)

        self.saved.emit(self._current_game.name)
        return True

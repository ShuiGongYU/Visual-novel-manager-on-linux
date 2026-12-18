import logging
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from core.game_manager import GameManager
from core.steamgrid_manager import SteamGridDbManager
from core.system_utils import SystemUtils
from core.vndb_manager import VndbManager
from services.workers.steamgrid_workers import SteamGridDbCoverWorker
from services.workers.vndb_workers import VndbWorker

logger = logging.getLogger(__name__)


class GameMetadataService(QObject):
    """封装 VNDB 与 SteamGridDB 元数据及封面后台拉取的单例服务。"""

    _instance: Optional["GameMetadataService"] = None

    metadata_updated = Signal(str)

    @classmethod
    def get_instance(cls) -> "GameMetadataService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._vndb_workers: dict[str, Any] = {}
        self._sgdb_workers: dict[str, Any] = {}
        self._retired_workers: set[Any] = set()

    def _retire_worker(self, prev: Any) -> None:
        if prev is None:
            return
        if hasattr(prev, "cancel"):
            prev.cancel()
        self._retired_workers.add(prev)

    def _release_worker(self, worker: Any) -> None:
        self._retired_workers.discard(worker)

    def fetch_vndb(self, name: str, vndb_id: str, current_cover_path: str = "") -> None:
        """异步拉取 VNDB 元数据与封面并写回游戏记录。"""
        if not name or not vndb_id:
            return
        prev = self._vndb_workers.pop(name, None)
        self._retire_worker(prev)

        worker = VndbWorker(name, vndb_id, current_cover_path)
        self._vndb_workers[name] = worker
        worker.finished.connect(lambda gname, results, w=worker: self._on_vndb_finished(w, gname, results))
        worker.start()

    def fetch_sgdb_cover(self, name: str, sgdb_id: int) -> bool:
        """异步拉取 SteamGridDB 主竖版封面；未配置 API key 时直接返回 False。"""
        api_key = SteamGridDbManager._get_api_key()
        if not api_key:
            return False

        prev = self._sgdb_workers.pop(name, None)
        self._retire_worker(prev)

        worker = SteamGridDbCoverWorker(name, sgdb_id, api_key)
        self._sgdb_workers[name] = worker
        worker.cover_ready.connect(
            lambda gname, cover_path, source_url, w=worker: self._on_sgdb_cover_finished(
                w, gname, cover_path, source_url
            )
        )
        worker.finished.connect(lambda w=worker: self._release_worker(w))
        worker.start()
        return True

    def _on_vndb_finished(self, worker: Any, game_name: str, results: list) -> None:
        self._release_worker(worker)
        if self._vndb_workers.get(game_name) is not worker:
            # 已有同名游戏的新任务在途，丢弃旧任务结果
            return
        self._vndb_workers.pop(game_name, None)

        if not results:
            return

        vn_id = results[0].get("id")
        og_title = VndbManager.get_original_title(results[0])
        developers = VndbManager.get_developers(results[0])
        target_path = results[0].get("target_path")

        game_card = GameManager.get_game(game_name)
        if game_card:
            cover_path = SystemUtils.get_cover_path(cover_path=target_path, vndb_id=vn_id)
            logger.debug(
                "[on_vndb_finished] overwriting cover_path '%s' -> '%s'",
                game_card.cover_path,
                cover_path,
            )
            game_card.ogtitle = og_title
            game_card.cover_path = cover_path
            game_card.developers = developers
            GameManager.update_game(game_name, game_card.to_dict())

        self.metadata_updated.emit(game_name)

    def _on_sgdb_cover_finished(
        self, worker: Any, game_name: str, cover_path: str, source_url: str
    ) -> None:
        self._release_worker(worker)
        if self._sgdb_workers.get(game_name) is not worker:
            return
        self._sgdb_workers.pop(game_name, None)

        if not cover_path:
            logger.warning("No SteamGridDB cover was downloaded for %s.", game_name)
            return

        game_card = GameManager.get_game(game_name)
        if not game_card:
            return

        game_card.cover_path = cover_path
        game_card.cover_source_url = source_url
        GameManager.update_game(game_name, game_card.to_dict())
        self.metadata_updated.emit(game_name)

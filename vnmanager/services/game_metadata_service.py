import logging
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.metadata.merger import SUPPORTED_SOURCES
from core.metadata.models import MetadataRecord
from core.settings_manager import SettingsManager
from core.steamgrid_manager import SteamGridDbManager
from services.cover_blur_service import CoverBlurService
from services.metadata.workers import MetadataAggregateWorker
from services.settings_service import SettingsService
from services.workers.steamgrid_workers import SteamGridDbCoverWorker

logger = logging.getLogger(__name__)


class GameMetadataService(QObject):
    """封装多数据源聚合与 SteamGridDB 封面后台拉取的单例服务。"""

    _instance: Optional["GameMetadataService"] = None

    metadata_updated = Signal(str)

    @classmethod
    def get_instance(cls) -> "GameMetadataService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._meta_workers: dict[str, Any] = {}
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

    @staticmethod
    def _read_metadata_options() -> tuple[list[str], dict[str, list[str]], int, str]:
        settings = SettingsManager()
        enabled: list[str] = []
        source_keys = {
            "vndb": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_VNDB_ENABLED}",
            "bangumi": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_ENABLED}",
            "ymgal": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_YMGAL_ENABLED}",
        }
        for src in SUPPORTED_SOURCES:
            if SettingsService.read(settings, source_keys[src]):
                enabled.append(src)

        priorities = SettingsService.read(
            settings,
            f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_FIELD_PRIORITIES}",
        )
        timeout_sec = int(
            SettingsService.read(
                settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TIMEOUT}",
            )
        )
        bgm_token = str(
            SettingsService.read(
                settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}",
            )
            or ""
        )
        return enabled, priorities, timeout_sec, bgm_token

    def fetch_metadata(
        self,
        name: str,
        source_ids: Optional[dict[str, str]] = None,
        current_cover_path: str = "",
    ) -> None:
        """异步并发拉取所有启用源的元数据并按字段优先级写回游戏记录。"""
        if not name and not any((source_ids or {}).values()):
            return

        enabled, priorities, timeout_sec, bgm_token = self._read_metadata_options()
        merged_ids = dict(source_ids or {})
        card = GameManager.get_game(name) if name else None
        if card is not None:
            if not merged_ids.get("vndb") and card.vndb:
                merged_ids["vndb"] = card.vndb
            if not merged_ids.get("bangumi") and card.bangumi:
                merged_ids["bangumi"] = card.bangumi
            if not merged_ids.get("ymgal") and card.ymgal:
                merged_ids["ymgal"] = card.ymgal

        # 若显式指定了某个源 ID 而该源当前未开启，仍允许本次按 ID 拉取
        for src, sid in merged_ids.items():
            if sid and src in SUPPORTED_SOURCES and src not in enabled:
                enabled.append(src)

        if not enabled:
            return

        prev = self._meta_workers.pop(name, None)
        self._retire_worker(prev)

        worker = MetadataAggregateWorker(
            name,
            source_ids=merged_ids,
            enabled_sources=enabled,
            field_priorities=priorities,
            timeout_seconds=timeout_sec,
            current_cover_path=current_cover_path,
            bangumi_token=bgm_token,
        )
        self._meta_workers[name] = worker
        worker.finished.connect(
            lambda gname, payload, w=worker: self._on_metadata_finished(w, gname, payload)
        )
        worker.start()

    def fetch_vndb(self, name: str, vndb_id: str, current_cover_path: str = "") -> None:
        """兼容旧接口：以指定 VNDB ID 触发聚合元数据拉取。"""
        if not name or not vndb_id:
            return
        self.fetch_metadata(
            name,
            source_ids={"vndb": vndb_id},
            current_cover_path=current_cover_path,
        )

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

    def _on_metadata_finished(self, worker: Any, game_name: str, payload: Any) -> None:
        self._release_worker(worker)
        if self._meta_workers.get(game_name) is not worker:
            return
        self._meta_workers.pop(game_name, None)

        if not isinstance(payload, dict):
            return
        record = payload.get("record")
        if not isinstance(record, MetadataRecord):
            return

        cover_path = str(payload.get("cover_path") or "")
        game_card = GameManager.get_game(game_name)
        if game_card:
            og_title = record.original_title or record.title
            if og_title:
                game_card.ogtitle = og_title
            if cover_path:
                game_card.cover_path = cover_path
                CoverBlurService.get_instance().request_blur(cover_path)
            if record.cover_url:
                game_card.cover_source_url = record.cover_url
            if record.developers:
                game_card.developers = list(record.developers)
            if record.tags and not game_card.tags:
                game_card.tags = list(record.tags)
            if not game_card.vndb and record.source_ids.get("vndb"):
                game_card.vndb = record.source_ids["vndb"]
            if not game_card.bangumi and record.source_ids.get("bangumi"):
                game_card.bangumi = record.source_ids["bangumi"]
            if not game_card.ymgal and record.source_ids.get("ymgal"):
                game_card.ymgal = record.source_ids["ymgal"]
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
        CoverBlurService.get_instance().request_blur(cover_path)
        self.metadata_updated.emit(game_name)

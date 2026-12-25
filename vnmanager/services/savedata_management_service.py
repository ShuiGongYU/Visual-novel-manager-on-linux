import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QUrl

from core.game_manager import GameManager
from core.metadata.detail_store import DetailStore
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.savedata_manager import SavedataManager
from services.game_metadata_service import GameMetadataService

logger = logging.getLogger(__name__)


class SavedataManagementService:
    """存档管理窗口的行数据、配置写入、自动检测与复制到 prefix 等无界面逻辑。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SavedataManagementService", text)

    @staticmethod
    def summary(game_data: dict[str, Any]) -> str:
        savedata_config = SavedataManager.get_savedata_config(game_data)
        if savedata_config.get("mode") == "files":
            count = sum(len(group.get("files", [])) for group in savedata_config.get("file_groups", []))
            return SavedataManagementService._tr("{0} selected files").format(count) if count else ""
        folders = savedata_config.get("folders", [])
        if not folders:
            return ""
        excluded = sum(len(folder.get("excluded", [])) for folder in folders)
        if len(folders) == 1 and excluded == 0:
            return folders[0].get("path", "")
        return SavedataManagementService._tr("{0} folders ({1} excluded)").format(len(folders), excluded)

    @staticmethod
    def build_row(
        name: str,
        game_data: dict[str, Any],
        *,
        display_name: str = "",
    ) -> dict[str, Any]:
        row_name = game_data.get("name", name)
        return {
            "name": row_name,
            "displayName": display_name or row_name,
            "summary": SavedataManagementService.summary(game_data),
            "prefix": str(game_data.get("prefix", "") or ""),
            "gdrive": bool(game_data.get("gdrive", False)),
            "canCopy": SavedataManager.is_savedata_inside_prefix(game_data),
        }

    @staticmethod
    def _display_name_for(
        name: str,
        game_data: dict[str, Any],
        context: tuple[str, str, list[str]],
        store: DetailStore,
    ) -> str:
        card = GameCard.from_dict(name, game_data)
        return GameMetadataService.resolve_card_display_title(
            card, context=context, detail_store=store
        )

    @staticmethod
    def load_rows() -> list[dict[str, Any]]:
        """按最近游玩倒序返回全部游戏的行数据。"""
        games = GameManager._load_data()
        ordered = sorted(games.items(), key=lambda item: item[1].get("last_played", ""), reverse=True)
        context = GameMetadataService.read_title_display_context()
        store = DetailStore()
        return [
            SavedataManagementService.build_row(
                name,
                data,
                display_name=SavedataManagementService._display_name_for(name, data, context, store),
            )
            for name, data in ordered
        ]

    @staticmethod
    def _build_latest_row(name: str) -> dict[str, Any]:
        data = SavedataManagementService.game_data(name)
        context = GameMetadataService.read_title_display_context()
        display_name = SavedataManagementService._display_name_for(name, data, context, DetailStore())
        return SavedataManagementService.build_row(name, data, display_name=display_name)

    @staticmethod
    def game_data(name: str) -> dict[str, Any]:
        card = GameManager.get_game(name)
        if card is None:
            raise ValueError(SavedataManagementService._tr("Game '{0}' not found.").format(name))
        return card.to_dict()

    @staticmethod
    def config_for(name: str) -> dict[str, Any]:
        return SavedataManager.get_savedata_config(SavedataManagementService.game_data(name))

    @staticmethod
    def apply_config(name: str, savedata_config: dict[str, Any]) -> dict[str, Any]:
        """写入存档配置，GameManager 会据此回算 savedata_path，返回最新行数据。"""
        SavedataManagementService.game_data(name)
        GameManager.update_game(name, {"savedata": dict(savedata_config or {})})
        return SavedataManagementService._build_latest_row(name)

    @staticmethod
    def auto_detect(name: str) -> Optional[dict[str, Any]]:
        """自动检测存档目录，成功写入单文件夹配置并返回最新行数据，未找到返回 None。"""
        data = SavedataManagementService.game_data(name)
        detected = SavedataManager.auto_detect_savedata_folder(data)
        if not detected:
            return None
        savedata_config = {
            "version": 1,
            "mode": "folders",
            "folders": [{"path": detected, "excluded": [], "source_id": "primary"}],
            "file_groups": [],
        }
        return SavedataManagementService.apply_config(name, savedata_config)

    @staticmethod
    def prefix_names() -> list[str]:
        return sorted(PrefixManager.get_prefix_json().keys())

    @staticmethod
    def copy_to_prefix(name: str, prefix: str, overwrite: bool) -> None:
        """复制存档到目标 prefix，目标已存在且未允许覆盖时 FileExistsError 透传给上层确认。"""
        SavedataManager.copy_savedata_to_prefix(
            SavedataManagementService.game_data(name), prefix, overwrite=overwrite
        )

    @staticmethod
    def set_gdrive(name: str, enabled: bool) -> None:
        SavedataManagementService.game_data(name)
        GameManager.update_game(name, {"gdrive": bool(enabled)})

    @staticmethod
    def relative_exclusions(folder_path: str, file_urls: list) -> list[str]:
        """把排除文件换算为相对存档目录的路径，越界时抛出 ValueError。"""
        folder_local = QUrl(folder_path).toLocalFile() or (folder_path or "")
        if not folder_local:
            raise ValueError(SavedataManagementService._tr("Excluded files must be inside the selected folder."))
        root = Path(folder_local).resolve()
        relatives: list[str] = []
        for raw in file_urls or []:
            local = QUrl(str(raw)).toLocalFile() or str(raw)
            try:
                relatives.append(Path(local).resolve().relative_to(root).as_posix())
            except ValueError:
                raise ValueError(SavedataManagementService._tr("Excluded files must be inside the selected folder.")) from None
        return sorted(set(relatives))

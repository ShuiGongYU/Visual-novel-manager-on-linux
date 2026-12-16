import logging

from PySide6.QtCore import QObject, Signal

from core import config
from core.settings_manager import SettingsManager
from services.workers.savedata_workers import GdriveSyncWorker

logger = logging.getLogger(__name__)


class SavedataSyncService(QObject):
    """管理存档 Google Drive 后台同步 Worker 与 Qt 结果信号的单例服务。"""

    _instance = None

    gdrive_sync_succeeded = Signal(str, dict)
    gdrive_sync_failed = Signal(str, str)

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        self._gdrive_sync_workers = {}
        self.user_settings = SettingsManager()

    def start_gdrive_sync(self, name: str, game_data: dict, conflict_resolution: str = "defer"):
        savedata_settings = self.user_settings.get(config.USER_CONF_SAVEDATA, {})
        if not savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False):
            return

        # 同一游戏已有同步任务在跑时直接跳过，防止重复启动
        if name in self._gdrive_sync_workers:
            logger.warning(f"Gdrive sync already in progress for '{name}'. Skipping duplicate request.")
            return

        worker = GdriveSyncWorker(game_data, conflict_resolution=conflict_resolution)
        worker.sync_succeeded.connect(self._on_gdrive_sync_succeeded)
        worker.sync_failed.connect(self._on_gdrive_sync_failed)
        worker.finished.connect(lambda: self._gdrive_sync_workers.pop(name, None))

        self._gdrive_sync_workers[name] = worker
        worker.start()

    def _on_gdrive_sync_succeeded(self, name: str, result: dict):
        logger.info(f"Gdrive sync completed for '{name}': {result}")
        self.gdrive_sync_succeeded.emit(name, result)

    def _on_gdrive_sync_failed(self, name: str, error_message: str):
        self.gdrive_sync_failed.emit(name, error_message)

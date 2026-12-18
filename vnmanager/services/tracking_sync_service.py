import logging

from PySide6.QtCore import QObject, Signal

from services.workers.tracking_workers import TrackingSyncWorker

logger = logging.getLogger(__name__)


class TrackingSyncService(QObject):
    """管理游玩时长日志 Google Drive 后台同步 Worker 与 Qt 结果信号的单例服务。"""

    _instance = None

    gdrive_sync_succeeded = Signal(object, dict)
    gdrive_sync_failed = Signal(object, str)

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        self._gdrive_sync_workers = {}

    def start_gdrive_sync(self, game_or_path):
        """
        Starts background GDrive sync for a game/path.
        Args:
            game_or_path: GameCard instance or executable path string.
        """
        worker_key = getattr(game_or_path, "name", str(game_or_path))

        # 同一目标已有同步任务在跑时直接跳过，防止重复启动
        if worker_key in self._gdrive_sync_workers:
            logger.warning(f"Tracking sync already in progress for '{worker_key}'. Skipping duplicate request.")
            return

        worker = TrackingSyncWorker(game_or_path)
        worker.sync_succeeded.connect(self._on_gdrive_sync_succeeded)
        worker.sync_failed.connect(self._on_gdrive_sync_failed)
        worker.finished.connect(lambda: self._gdrive_sync_workers.pop(worker_key, None))

        self._gdrive_sync_workers[worker_key] = worker
        worker.start()

    def _on_gdrive_sync_succeeded(self, game_or_path, result: dict):
        logger.info(f"Tracking sync completed for '{game_or_path}': {result.get('status')}")
        self.gdrive_sync_succeeded.emit(game_or_path, result)

    def _on_gdrive_sync_failed(self, game_or_path, error_message: str):
        self.gdrive_sync_failed.emit(game_or_path, error_message)

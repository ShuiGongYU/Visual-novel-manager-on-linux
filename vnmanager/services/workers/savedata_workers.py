import logging

from PySide6.QtCore import Signal

from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


class GdriveSyncWorker(ManagedThread):
    """
    Runs SavedataManager.sync_savedata_to_gdrive() in a background thread
    """
    critical_on_exit = True
    sync_succeeded = Signal(str, dict)
    sync_failed = Signal(str, str)

    def __init__(self, game_data: dict, conflict_resolution: str = "defer"):
        super().__init__()
        self.game_data = game_data
        self.conflict_resolution = conflict_resolution

    def run(self):
        from core.savedata_manager import SavedataManager

        game_name = self.game_data.get("name", "")
        try:
            result = SavedataManager.sync_savedata_to_gdrive(self.game_data, conflict_resolution=self.conflict_resolution)
            self.sync_succeeded.emit(game_name, result)
        except Exception as e:
            logger.error(f"Gdrive sync failed for '{game_name}': {e}", exc_info=True)
            self.sync_failed.emit(game_name, str(e))

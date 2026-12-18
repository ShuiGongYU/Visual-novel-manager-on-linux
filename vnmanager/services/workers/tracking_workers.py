import logging

from PySide6.QtCore import Signal

from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


class TrackingSyncWorker(ManagedThread):
    """Runs LogManager.sync_tracking_to_gdrive() in a background thread."""
    critical_on_exit = True
    sync_succeeded = Signal(object, dict)
    sync_failed = Signal(object, str)

    def __init__(self, game_or_path):
        super().__init__()
        self.game_or_path = game_or_path

    def run(self):
        from core.timetracker.log_manager import LogManager

        try:
            manager = LogManager()
            result = manager.sync_tracking_to_gdrive(self.game_or_path)
            self.sync_succeeded.emit(self.game_or_path, result)
        except Exception as e:
            logger.error(f"Error syncing tracking log to GDrive for '{self.game_or_path}': {e}", exc_info=True)
            self.sync_failed.emit(self.game_or_path, str(e))

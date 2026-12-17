import logging

from PySide6.QtCore import Signal

from core.system_utils import SystemUtils
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


class SystemInfoWorker(ManagedThread):
    """后台采集系统信息与依赖软件支持情况。"""

    results_ready = Signal(dict, dict)

    def run(self):
        try:
            system_info = SystemUtils.get_system_info()
            software_info = SystemUtils.get_software_support()
            self.results_ready.emit(system_info, software_info)
        except Exception:
            logger.exception("Failed to load system information")
            self.results_ready.emit({}, {})

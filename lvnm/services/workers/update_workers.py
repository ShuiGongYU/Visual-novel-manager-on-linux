from PySide6.QtCore import Signal

from core.system_utils import SystemUtils
from services.managed_thread import ManagedThread


class UpdateCheckWorker(ManagedThread):
    """后台查询 GitHub 最新正式版本，仅在取得结果时发信号。"""

    results_ready = Signal(str, str)

    def run(self):
        tag, url = SystemUtils.get_latest_release_info()
        if tag and url:
            self.results_ready.emit(tag, url)

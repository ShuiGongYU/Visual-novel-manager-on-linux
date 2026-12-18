from typing import Any

from PySide6.QtCore import Signal

from services.managed_thread import ManagedThread


class RunnerReleasesWorker(ManagedThread):
    """后台分页拉取可用 Wine / Proton Runner 发布版本。"""

    releasesReady = Signal(int, list, str)

    def __init__(self, manager: Any, page: int, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._page = int(page)
        self._cancelled = False

    def cancel(self) -> None:
        """取消当前页请求，避免过期结果回传界面。"""
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        try:
            releases = self._manager.get_runner_all_releases(page=self._page)
        except Exception as exc:
            if not self._cancelled and not self.isInterruptionRequested():
                self.releasesReady.emit(self._page, [], str(exc))
            return

        if not self._cancelled and not self.isInterruptionRequested():
            self.releasesReady.emit(self._page, list(releases or []), "")

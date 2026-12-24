from typing import Any

from PySide6.QtCore import QCoreApplication, Signal

from core.runner_manager import RunnerFetchError, get_directory_size_dedup
from services.managed_thread import ManagedThread


def format_runner_fetch_error(exc: RunnerFetchError) -> str:
    """将纯 Python 的 RunnerFetchError 映射为可翻译的用户提示文案。"""
    if exc.kind == "rate_limit":
        return QCoreApplication.translate(
            "RunnerReleasesWorker",
            "GitHub API rate limit exceeded (HTTP %1). Please try again later.",
        ).replace("%1", str(exc.status_code or ""))
    if exc.kind == "http_error":
        return QCoreApplication.translate(
            "RunnerReleasesWorker",
            "Failed to fetch versions (HTTP %1).",
        ).replace("%1", str(exc.status_code or ""))
    if exc.kind == "invalid_json":
        return QCoreApplication.translate(
            "RunnerReleasesWorker",
            "Received an invalid response from GitHub.",
        )
    return QCoreApplication.translate(
        "RunnerReleasesWorker",
        "Network error while fetching versions. Check your connection and try again.",
    )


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
        except RunnerFetchError as exc:
            if not self._cancelled and not self.isInterruptionRequested():
                self.releasesReady.emit(self._page, [], format_runner_fetch_error(exc))
            return
        except Exception as exc:
            if not self._cancelled and not self.isInterruptionRequested():
                self.releasesReady.emit(self._page, [], str(exc))
            return

        if not self._cancelled and not self.isInterruptionRequested():
            self.releasesReady.emit(self._page, list(releases or []), "")


class RunnerSizeWorker(ManagedThread):
    """后台逐个统计已安装 Runner 目录占用空间（硬链接去重、不跟随符号链接）。"""

    sizeReady = Signal(int, str, int)

    def __init__(
        self,
        request_id: int,
        targets: list[tuple[str, str]],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._request_id = int(request_id)
        self._targets = list(targets)

    def cancel(self) -> None:
        self.requestInterruption()

    def run(self) -> None:
        for runner_key, runner_path in self._targets:
            size_bytes = get_directory_size_dedup(runner_path, self.isInterruptionRequested)
            if size_bytes < 0:
                return
            self.sizeReady.emit(self._request_id, runner_key, int(size_bytes))

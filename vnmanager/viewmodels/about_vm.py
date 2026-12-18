import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QObject, Signal, Slot

from core import config
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from services.desktop_service import DesktopService
from services.workers.update_workers import UpdateCheckWorker

logger = logging.getLogger(__name__)


class AboutModel(QObject):
    """关于页：版本与链接，进入页面时后台检查是否有新版本。"""

    newerChanged = Signal()

    def __init__(
        self,
        *,
        platform: PlatformProfile = CURRENT_PLATFORM,
        worker_factory: Callable[[], Any] = UpdateCheckWorker,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform
        self._worker_factory = worker_factory
        self._worker: Optional[Any] = None
        self._newer_tag = ""
        self._newer_url = ""

    version = Property(str, lambda self: config.VERSION, constant=True)
    githubUrl = Property(str, lambda self: config.GIT_URL, constant=True)
    wikiUrl = Property(str, lambda self: config.GIT_WIKI_URL, constant=True)
    wineprefixUrl = Property(str, lambda self: config.WINEPREFIX_URL, constant=True)
    showWineprefixGuide = Property(
        bool, lambda self: self._platform.supports(Feature.WINE_CONFIGURATION), constant=True
    )

    def get_newer_tag(self) -> str:
        return self._newer_tag

    newerTag = Property(str, get_newer_tag, notify=newerChanged)

    def get_newer_url(self) -> str:
        return self._newer_url

    newerUrl = Property(str, get_newer_url, notify=newerChanged)

    @Slot()
    def check(self) -> None:
        if self._worker is not None:
            return
        worker = self._worker_factory()
        worker.results_ready.connect(self._on_update_result)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_worker_finished(self) -> None:
        self._worker = None

    def _on_update_result(self, tag: str, url: str) -> None:
        if tag and url and tag.lstrip("v") != config.VERSION.lstrip("v"):
            self._newer_tag = tag
            self._newer_url = url
            self.newerChanged.emit()

    @Slot(str)
    def openUrl(self, url: str) -> None:
        url = str(url or "")
        if url.startswith(("https://", "http://")):
            DesktopService.open_url(url)
        else:
            logger.warning("拒绝打开非 http(s) 链接: %r", url)

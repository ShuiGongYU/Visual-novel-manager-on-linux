import gc
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Qt, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickWindow

from core.memory import release_free_memory

_DEBOUNCE_MS = 1500


class MemoryReclaimer(QObject):
    """在页面卸载、窗口失焦或游戏启动后合并执行一次内存回收。"""

    def __init__(
        self,
        engine: QQmlEngine,
        parent: Optional[QObject] = None,
        window: Optional[QQuickWindow] = None,
    ) -> None:
        super().__init__(parent)
        self._engine = engine
        self._window = window
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DEBOUNCE_MS)
        self._timer.timeout.connect(self.reclaim)

        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.applicationStateChanged.connect(self._on_application_state_changed)

    @Slot()
    def request(self) -> None:
        self._timer.start()

    @Slot()
    def reclaim(self) -> None:
        self._engine.collectGarbage()
        gc.collect()
        self._engine.trimComponentCache()
        if self._window is not None:
            self._window.releaseResources()
        release_free_memory()

    @Slot(Qt.ApplicationState)
    def _on_application_state_changed(self, state: Qt.ApplicationState) -> None:
        if state != Qt.ApplicationState.ApplicationActive:
            self.request()

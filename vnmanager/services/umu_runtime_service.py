from PySide6.QtCore import QObject, Signal

from core.launchers.launcher_wine_game import umu_runtime_events


class UmuRuntimeService(QObject):
    """将 core 的 umu_runtime_events 桥接为 Qt 信号，供 UI 在主线程安全接收。"""

    _instance = None

    setup_started = Signal(str)
    setup_finished = Signal(str)

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        umu_runtime_events.setup_started.subscribe(self.setup_started.emit)
        umu_runtime_events.setup_finished.subscribe(self.setup_finished.emit)

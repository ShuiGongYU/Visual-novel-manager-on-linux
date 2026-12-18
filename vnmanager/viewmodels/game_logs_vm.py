from typing import Any, Optional

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from services.game_process_manager import GameProcessManager


class GameLogs(QObject):
    """独立日志窗口共享视图模型：按游戏名轮询活跃与历史运行输出。"""

    logUpdated = Signal(str)

    def __init__(
        self,
        *,
        process_manager: Optional[GameProcessManager] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._process_mgr = process_manager or GameProcessManager.get_instance()
        self._watches: dict[str, dict[str, Any]] = {}

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._poll_all)

    @Slot(str)
    def watch(self, name: str) -> None:
        if not name:
            return
        if name not in self._watches:
            self._watches[name] = {
                "runner": None,
                "history_buffer": "",
                "last_rendered": "",
            }
        self._poll_one(name)
        if not self._timer.isActive():
            self._timer.start()

    @Slot(str)
    def unwatch(self, name: str) -> None:
        self._watches.pop(name, None)
        if not self._watches and self._timer.isActive():
            self._timer.stop()

    @Slot(str, result=str)
    def text(self, name: str) -> str:
        state = self._watches.get(name)
        if state is None:
            return ""
        return str(state.get("last_rendered", ""))

    def _poll_all(self) -> None:
        for name in list(self._watches.keys()):
            self._poll_one(name)

    def _poll_one(self, name: str) -> None:
        state = self._watches.get(name)
        if state is None:
            return

        data = self._process_mgr.active_runners.get(name)
        if not data:
            data = self._process_mgr.runners_logs.get(name)

        is_new_runner = hasattr(data, "get_full_log") and data != state["runner"]
        if is_new_runner:
            if state["last_rendered"]:
                state["history_buffer"] = (
                    state["last_rendered"] + "\n\n--- New Instance Started ---\n\n"
                )
            state["runner"] = data

        if hasattr(data, "get_full_log"):
            full_display_content = state["history_buffer"] + str(data.get_full_log())
        elif isinstance(data, str):
            full_display_content = state["history_buffer"] + data
        else:
            return

        if state["last_rendered"] != full_display_content:
            state["last_rendered"] = full_display_content
            self.logUpdated.emit(name)

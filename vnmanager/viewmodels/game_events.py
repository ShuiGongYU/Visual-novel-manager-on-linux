from typing import Optional

from PySide6.QtCore import QObject, Signal


class GameEvents(QObject):
    """跨视图模型传递游戏数据已变更事件的通知对象。"""

    gamesChanged = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)

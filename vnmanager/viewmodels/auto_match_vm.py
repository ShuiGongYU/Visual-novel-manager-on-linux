from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from services.metadata.auto_match_service import AutoMatchService


class AutoMatchViewModel(QObject):
    """侧栏元数据自动匹配进度与结果汇总视图模型。"""

    stateChanged = Signal()
    recordsPullRequested = Signal(list)

    def __init__(
        self,
        *,
        service: Optional[AutoMatchService] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._service = service if service is not None else AutoMatchService.get_instance()
        self._running = False
        self._result_visible = False
        self._current = 0
        self._total = 0
        self._matched_count = 0
        self._skipped_count = 0

        self._service.runningChanged.connect(self._on_running_changed)
        self._service.progress.connect(self._on_progress)
        self._service.matched.connect(self._on_matched)
        self._service.skipped.connect(self._on_skipped)
        self._service.finished.connect(self._on_finished)
        self._service.batchRecordsPullRequested.connect(self.recordsPullRequested)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("AutoMatchViewModel", text)

    def get_running(self) -> bool:
        return self._running

    running = Property(bool, get_running, notify=stateChanged)

    def get_result_visible(self) -> bool:
        return self._result_visible

    resultVisible = Property(bool, get_result_visible, notify=stateChanged)

    def get_current(self) -> int:
        return self._current

    current = Property(int, get_current, notify=stateChanged)

    def get_total(self) -> int:
        return self._total

    total = Property(int, get_total, notify=stateChanged)

    def get_matched_count(self) -> int:
        return self._matched_count

    matchedCount = Property(int, get_matched_count, notify=stateChanged)

    def get_skipped_count(self) -> int:
        return self._skipped_count

    skippedCount = Property(int, get_skipped_count, notify=stateChanged)

    def get_summary_text(self) -> str:
        return self._tr("Matched {matched}, unmatched {skipped}").format(
            matched=self._matched_count,
            skipped=self._skipped_count,
        )

    summaryText = Property(str, get_summary_text, notify=stateChanged)

    @Slot(str, result=int)
    def completeLibrarySource(self, source: str) -> int:
        """按单一来源（vndb / bangumi）补全尚无详情的游戏，返回实际排队数。"""
        if self._running:
            return 0
        count = int(self._service.complete_library_source(source))
        return max(0, count)

    @Slot()
    def cancel(self) -> None:
        """取消当前自动匹配任务。"""
        self._service.cancel()

    @Slot()
    def dismiss(self) -> None:
        """收起匹配结果摘要。"""
        if not self._result_visible:
            return
        self._result_visible = False
        self.stateChanged.emit()

    def _on_running_changed(self, value: bool) -> None:
        is_running = bool(value)
        if is_running and not self._running:
            self._current = 0
            self._total = 0
            self._matched_count = 0
            self._skipped_count = 0
            self._result_visible = False
        self._running = is_running
        self.stateChanged.emit()

    def _on_progress(self, done: int, total: int) -> None:
        if not self._running:
            self._running = True
            self._result_visible = False
        self._current = max(0, int(done))
        self._total = max(0, int(total))
        self.stateChanged.emit()

    def _on_matched(self, _name: str, _item_id: str) -> None:
        self._matched_count += 1
        self.stateChanged.emit()

    def _on_skipped(self, _name: str) -> None:
        self._skipped_count += 1
        self.stateChanged.emit()

    def _on_finished(self) -> None:
        self._running = False
        if self._matched_count > 0 or self._skipped_count > 0 or self._total > 0:
            self._result_visible = True
        self.stateChanged.emit()

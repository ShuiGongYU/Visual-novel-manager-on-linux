from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core.accounts.collection_sync import (
    DIRECTION_DOWNLOAD,
    DIRECTION_UPLOAD,
    PLATFORM_BANGUMI,
    PLATFORM_VNDB,
    SyncPreview,
)
from core.accounts.errors import AccountError, AccountErrorKind
from services.accounts.collection_sync_service import CollectionSyncService, SyncConfirmResult
from services.accounts.workers import CollectionSyncConfirmWorker, CollectionSyncPreviewWorker


class CollectionSyncModel(QObject):
    """单个游戏的账号收藏手动同步视图模型，注册为 QML 单例 CollectionSync。"""

    changed = Signal()
    syncCompleted = Signal(str, str, str)

    def __init__(
        self,
        *,
        service: Optional[CollectionSyncService] = None,
        preview_worker_factory: Callable[..., Any] = CollectionSyncPreviewWorker,
        confirm_worker_factory: Callable[..., Any] = CollectionSyncConfirmWorker,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._service = service if service is not None else CollectionSyncService()
        self._preview_worker_factory = preview_worker_factory
        self._confirm_worker_factory = confirm_worker_factory

        self._worker: Optional[Any] = None
        self._retired: list[Any] = []
        self._request_id = 0

        self._state = "idle"
        self._game_name = ""
        self._platform = ""
        self._direction = ""
        self._diffs: list[dict[str, Any]] = []
        self._has_changes = False
        self._has_selected_changes = False
        self._remote_exists = False
        self._blocked_hint_key = ""
        self._error_kind = ""
        self._error_text = ""
        self._status_text = ""
        self._preview: Optional[SyncPreview] = None

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("CollectionSyncModel", text)

    def _error_message(self, kind: str, detail: str) -> str:
        mapping = {
            AccountErrorKind.NOT_LOGGED_IN.value: self._tr("Please sign in to this account before syncing."),
            AccountErrorKind.NO_ID.value: self._tr("This game does not have an ID linked for the selected platform."),
            AccountErrorKind.INVALID_TOKEN.value: self._tr("Your session has expired. Please sign in again."),
            AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                "Your token is missing required permissions."
            ),
            AccountErrorKind.RATE_LIMITED.value: self._tr("Too many requests. Please try again later."),
            AccountErrorKind.NETWORK.value: self._tr("Network error while syncing."),
        }
        return mapping.get(kind, detail or self._tr("Sync failed. Please try again."))

    state = Property(str, lambda self: self._state, notify=changed)
    busy = Property(bool, lambda self: self._state in ("previewing", "applying"), notify=changed)
    gameName = Property(str, lambda self: self._game_name, notify=changed)
    platform = Property(str, lambda self: self._platform, notify=changed)
    direction = Property(str, lambda self: self._direction, notify=changed)
    diffs = Property("QVariantList", lambda self: list(self._diffs), notify=changed)
    hasChanges = Property(bool, lambda self: self._has_changes, notify=changed)
    hasSelectedChanges = Property(bool, lambda self: self._has_selected_changes, notify=changed)
    remoteExists = Property(bool, lambda self: self._remote_exists, notify=changed)
    blockedHintKey = Property(str, lambda self: self._blocked_hint_key, notify=changed)
    errorKind = Property(str, lambda self: self._error_kind, notify=changed)
    errorText = Property(str, lambda self: self._error_text, notify=changed)
    statusText = Property(str, lambda self: self._status_text, notify=changed)

    def _forget(self, worker: Any) -> None:
        if worker in self._retired:
            self._retired.remove(worker)

    def _release_worker(self) -> None:
        worker, self._worker = self._worker, None
        if worker is None:
            return
        for sig_name, slot in (
            ("preview_ready", self._on_preview_ready),
            ("completed", self._on_confirm_completed),
            ("failed", self._on_failed),
        ):
            sig = getattr(worker, sig_name, None)
            if sig is None:
                continue
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        if hasattr(worker, "requestInterruption"):
            worker.requestInterruption()
        if worker.isRunning():
            self._retired.append(worker)
            worker.finished.connect(lambda w=worker: self._forget(w))

    def _apply_preview(self, preview: SyncPreview, *, state: str = "ready", status_text: str = "") -> None:
        self._preview = preview
        self._game_name = preview.game_name
        self._platform = preview.platform
        self._direction = preview.direction
        self._diffs = [item.to_dict() for item in preview.diffs]
        self._has_changes = preview.has_changes
        self._has_selected_changes = preview.has_selected_changes
        self._remote_exists = preview.remote_exists
        self._blocked_hint_key = preview.blocked_hint_key
        self._state = state
        self._error_kind = ""
        self._error_text = ""
        self._status_text = status_text
        self.changed.emit()

    @Slot(str, bool)
    def setFieldSelected(self, field: str, selected: bool) -> None:
        if self._preview is None or self._state not in ("ready", "remote_changed", "local_changed"):
            return
        updated = self._preview.with_field_selected(str(field or "").strip(), bool(selected))
        self._preview = updated
        self._diffs = [item.to_dict() for item in updated.diffs]
        self._has_selected_changes = updated.has_selected_changes
        self.changed.emit()

    @Slot(str, str, str)
    def preview(self, game_name: str, platform: str, direction: str) -> None:
        clean_game = str(game_name or "").strip()
        clean_platform = str(platform or "").strip().lower()
        clean_direction = str(direction or "").strip().lower()
        if clean_platform not in (PLATFORM_VNDB, PLATFORM_BANGUMI):
            return
        if clean_direction not in (DIRECTION_UPLOAD, DIRECTION_DOWNLOAD):
            return

        self._release_worker()
        self._request_id += 1
        req_id = self._request_id
        self._preview = None
        self._game_name = clean_game
        self._platform = clean_platform
        self._direction = clean_direction
        self._diffs = []
        self._has_changes = False
        self._has_selected_changes = False
        self._remote_exists = False
        self._blocked_hint_key = ""
        self._error_kind = ""
        self._error_text = ""
        self._status_text = self._tr("Fetching online data...")
        self._state = "previewing"

        worker = self._preview_worker_factory(
            self._service,
            req_id,
            clean_game,
            clean_platform,
            clean_direction,
        )
        worker.preview_ready.connect(self._on_preview_ready)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        self.changed.emit()
        worker.start()

    @Slot()
    def confirm(self) -> None:
        if self._preview is None or self._state not in ("ready", "remote_changed", "local_changed"):
            return
        if not self._preview.has_selected_changes:
            return
        self._release_worker()
        self._request_id += 1
        req_id = self._request_id
        self._state = "applying"
        self._error_kind = ""
        self._error_text = ""
        self._status_text = self._tr("Applying changes...")

        worker = self._confirm_worker_factory(self._service, req_id, self._preview)
        worker.completed.connect(self._on_confirm_completed)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        self.changed.emit()
        worker.start()

    @Slot()
    def cancel(self) -> None:
        self._release_worker()
        self._request_id += 1
        self._preview = None
        self._diffs = []
        self._has_changes = False
        self._has_selected_changes = False
        self._remote_exists = False
        self._blocked_hint_key = ""
        self._error_kind = ""
        self._error_text = ""
        self._status_text = ""
        self._state = "idle"
        self.changed.emit()

    def _on_preview_ready(self, request_id: int, preview: SyncPreview) -> None:
        if request_id != self._request_id:
            return
        self._release_worker()
        self._apply_preview(preview, state="ready")

    def _on_confirm_completed(self, request_id: int, result: SyncConfirmResult) -> None:
        if request_id != self._request_id:
            return
        self._release_worker()
        if result.local_updates and self._preview is not None:
            try:
                result = self._service.apply_local_updates(self._preview, result)
            except AccountError as exc:
                self._on_failed(request_id, exc.kind.value, exc.message)
                return
        if (result.remote_changed or result.local_changed) and result.new_preview is not None:
            if result.local_changed and result.remote_changed:
                state = "remote_changed"
                status = self._tr("Local and online data changed. Please review the updated differences.")
            elif result.local_changed:
                state = "local_changed"
                status = self._tr("Local data changed. Please review the updated differences.")
            else:
                state = "remote_changed"
                status = self._tr("Online data changed. Please review the updated differences.")
            self._apply_preview(result.new_preview, state=state, status_text=status)
            return
        self._preview = None
        self._has_selected_changes = False
        self._state = "done"
        self._status_text = self._tr("Sync completed.")
        self.changed.emit()
        self.syncCompleted.emit(self._game_name, self._platform, self._direction)

    def _on_failed(self, request_id: int, kind: str, detail: str) -> None:
        if request_id != self._request_id:
            return
        self._release_worker()
        msg = self._error_message(kind, detail)
        self._error_kind = kind
        self._error_text = msg
        self._status_text = ""
        if kind == AccountErrorKind.NO_ID.value:
            self._state = "no_id"
        elif kind == AccountErrorKind.NOT_LOGGED_IN.value:
            self._state = "not_logged_in"
        else:
            self._state = "error"
        self.changed.emit()

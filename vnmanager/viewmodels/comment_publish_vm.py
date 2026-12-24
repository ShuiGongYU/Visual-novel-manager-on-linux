from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.accounts.collection_sync import BANGUMI_STATUS_TO_TYPE
from core.accounts.errors import AccountErrorKind
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.comment_publish_service import (
    ACTION_CLEAR,
    ACTION_PUBLISH,
    ACTION_STATE_SYNC,
    OUTCOME_CLEARED,
    OUTCOME_CLEAR_SKIPPED,
    OUTCOME_NEEDS_OVERWRITE,
    OUTCOME_NEEDS_STATUS,
    OUTCOME_PUBLISHED,
    OUTCOME_STATE_SKIPPED_NO_STATUS,
    OUTCOME_STATE_SYNCED,
    OUTCOME_UNCHANGED,
    CommentPublishRequest,
    CommentPublishResult,
    CommentPublishService,
)
from services.accounts.workers import CommentPublishWorker
from services.settings_service import SettingsService

_KEY_BGM_AUTO_SYNC = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_AUTO_SYNC_STATE}"


class CommentPublishModel(QObject):
    """公开短评自动上传/清空 Bangumi 的独立视图模型，注册为 QML 单例 CommentPublish。"""

    changed = Signal()
    toastRequested = Signal(str, str)
    localStatusUpdated = Signal(str, str)

    def __init__(
        self,
        *,
        service: Optional[CommentPublishService] = None,
        worker_factory: Callable[..., Any] = CommentPublishWorker,
        game_manager: Any = GameManager,
        settings: Optional[SettingsManager] = None,
        accounts_service: Optional[AccountsService] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._accounts = accounts_service if accounts_service is not None else AccountsService()
        self._service = service if service is not None else CommentPublishService(self._accounts)
        self._worker_factory = worker_factory
        self._game_manager = game_manager
        self._settings = settings if settings is not None else SettingsManager()

        self._next_request_id = 0
        self._active_worker: Optional[Any] = None
        self._active_request: Optional[CommentPublishRequest] = None
        self._queue: list[CommentPublishRequest] = []
        self._pending_prompt: Optional[CommentPublishRequest] = None
        self._prompt_state = "idle"
        self._prompt_remote_comment = ""
        self._prompt_reasked = False
        self._disposed = False

        if hasattr(self._game_manager, "game_renamed"):
            self._game_manager.game_renamed.subscribe(self._on_game_renamed)
        self.destroyed.connect(self.dispose)

    @Slot()
    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        if hasattr(self._game_manager, "game_renamed"):
            self._game_manager.game_renamed.unsubscribe(self._on_game_renamed)
        self._queue.clear()
        self._clear_prompt(emit=False)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("CommentPublishModel", text)

    def _error_message(self, kind: str, action: str) -> str:
        if action == ACTION_STATE_SYNC:
            mapping = {
                AccountErrorKind.INVALID_TOKEN.value: self._tr(
                    "Saved locally. Bangumi session expired; retry from the sync menu after signing in."
                ),
                AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                    "Saved locally. Missing Bangumi permission; retry from the sync menu."
                ),
                AccountErrorKind.RATE_LIMITED.value: self._tr(
                    "Saved locally. Bangumi rate limit reached; retry from the sync menu."
                ),
                AccountErrorKind.NETWORK.value: self._tr(
                    "Saved locally. Network error syncing to Bangumi; retry from the sync menu."
                ),
            }
            return mapping.get(
                kind,
                self._tr("Saved locally. Sync to Bangumi failed; retry from the sync menu."),
            )

        if action == ACTION_CLEAR:
            mapping = {
                AccountErrorKind.NOT_LOGGED_IN.value: self._tr(
                    "Local comment updated. Sign in to Bangumi to clear the online comment from the sync menu."
                ),
                AccountErrorKind.NO_ID.value: self._tr(
                    "Local comment updated. No Bangumi ID linked, so the online comment was not cleared."
                ),
                AccountErrorKind.INVALID_TOKEN.value: self._tr(
                    "Bangumi session expired. Sign in again and clear from the sync menu."
                ),
                AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                    "Missing Bangumi permission. Clear the online comment from the sync menu."
                ),
                AccountErrorKind.RATE_LIMITED.value: self._tr(
                    "Too many requests to Bangumi. You can retry from the sync menu."
                ),
                AccountErrorKind.NETWORK.value: self._tr(
                    "Network error while clearing Bangumi comment. You can retry from the sync menu."
                ),
            }
            return mapping.get(
                kind,
                self._tr("Failed to clear Bangumi comment. You can retry from the sync menu."),
            )

        mapping = {
            AccountErrorKind.NOT_LOGGED_IN.value: self._tr(
                "Comment saved locally. Sign in to Bangumi, then upload from the sync menu."
            ),
            AccountErrorKind.NO_ID.value: self._tr(
                "Comment saved locally. Link a Bangumi ID, then upload from the sync menu."
            ),
            AccountErrorKind.INVALID_TOKEN.value: self._tr(
                "Comment saved locally. Bangumi session expired; retry from the sync menu after signing in."
            ),
            AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                "Comment saved locally. Missing Bangumi permission; retry from the sync menu."
            ),
            AccountErrorKind.RATE_LIMITED.value: self._tr(
                "Comment saved locally. Bangumi rate limit reached; retry from the sync menu."
            ),
            AccountErrorKind.NETWORK.value: self._tr(
                "Comment saved locally. Network error uploading to Bangumi; retry from the sync menu."
            ),
        }
        return mapping.get(
            kind,
            self._tr("Comment saved locally. Upload to Bangumi failed; retry from the sync menu."),
        )

    promptState = Property(str, lambda self: self._prompt_state, notify=changed)
    promptVisible = Property(
        bool,
        lambda self: self._prompt_state in (OUTCOME_NEEDS_STATUS, OUTCOME_NEEDS_OVERWRITE),
        notify=changed,
    )
    promptGameName = Property(
        str,
        lambda self: self._pending_prompt.game_name if self._pending_prompt is not None else "",
        notify=changed,
    )
    promptRemoteComment = Property(str, lambda self: self._prompt_remote_comment, notify=changed)
    promptNewComment = Property(
        str,
        lambda self: self._pending_prompt.comment if self._pending_prompt is not None else "",
        notify=changed,
    )
    promptReasked = Property(bool, lambda self: self._prompt_reasked, notify=changed)
    busy = Property(bool, lambda self: self._active_worker is not None, notify=changed)
    pendingCount = Property(int, lambda self: len(self._queue), notify=changed)

    def isGameBusy(self, game_name: str) -> bool:
        """检查指定游戏是否有正在进行或排队中的上传/同步请求。"""
        clean = str(game_name or "").strip()
        if not clean:
            return False
        if self._active_request is not None and self._active_request.game_name == clean:
            return True
        if any(item.game_name == clean for item in self._queue):
            return True
        return self._pending_prompt is not None and self._pending_prompt.game_name == clean

    def _on_game_renamed(self, old_name: str, new_name: str) -> None:
        if not old_name or not new_name or old_name == new_name:
            return
        self._queue = [
            replace(req, game_name=new_name) if req.game_name == old_name else req
            for req in self._queue
        ]
        if self._active_request is not None and self._active_request.game_name == old_name:
            self._active_request = replace(self._active_request, game_name=new_name)
        if self._pending_prompt is not None and self._pending_prompt.game_name == old_name:
            self._pending_prompt = replace(self._pending_prompt, game_name=new_name)
            self.changed.emit()

    def _build_snapshot(
        self,
        game_name: str,
        action: str,
        comment: str,
        previous_comment: str,
    ) -> Optional[CommentPublishRequest]:
        clean_game = str(game_name or "").strip()
        if not clean_game:
            return None
        card = self._game_manager.get_game(clean_game)
        if card is None:
            return None
        self._next_request_id += 1
        return CommentPublishRequest(
            request_id=self._next_request_id,
            game_name=clean_game,
            bangumi_id=str(getattr(card, "bangumi", "") or "").strip(),
            action=action,
            comment=str(comment or "").strip() if action == ACTION_PUBLISH else "",
            previous_comment=str(previous_comment or ""),
            local_status=str(getattr(card, "status", "") or ""),
            private_comment=bool(getattr(card, "private_comment", False)),
        )

    def _clear_prompt(self, *, emit: bool = True) -> None:
        changed = self._prompt_state != "idle" or self._pending_prompt is not None
        self._pending_prompt = None
        self._prompt_state = "idle"
        self._prompt_remote_comment = ""
        self._prompt_reasked = False
        if emit and changed:
            self.changed.emit()

    @staticmethod
    def _inherit_baseline(request: CommentPublishRequest, old: CommentPublishRequest) -> CommentPublishRequest:
        """被取代的请求从未上传，连续编辑时沿用它的编辑前文本与线上比对。"""
        if request.previous_comment != old.comment:
            return request
        return replace(request, previous_comment=old.previous_comment)

    def _enqueue(self, request: CommentPublishRequest) -> None:
        if request.action == ACTION_STATE_SYNC:
            self._enqueue_state_sync(request)
            return

        # 若同游戏正在等待用户弹窗决策，直接用新请求取代旧决策
        if self._pending_prompt is not None and self._pending_prompt.game_name == request.game_name:
            request = self._inherit_baseline(request, self._pending_prompt)
            self._clear_prompt(emit=True)

        # 按「游戏 + 类型」取代：只合并同游戏的短评/清空请求，绝不动状态评分请求
        replaced = False
        next_queue: list[CommentPublishRequest] = []
        for item in self._queue:
            if item.game_name == request.game_name and item.action in (ACTION_PUBLISH, ACTION_CLEAR):
                request = self._inherit_baseline(request, item)
                if not replaced:
                    next_queue.append(request)
                    replaced = True
                continue
            next_queue.append(item)
        if not replaced:
            next_queue.append(request)
        self._queue = next_queue

        if self._active_worker is None:
            self._start_next()
        else:
            self.changed.emit()

    def _enqueue_state_sync(self, request: CommentPublishRequest) -> None:
        # 状态评分请求与短评请求互不取代，也不关闭短评等待弹窗；同游戏队列中合并字段
        merged = False
        next_queue: list[CommentPublishRequest] = []
        for item in self._queue:
            if item.game_name == request.game_name and item.action == ACTION_STATE_SYNC:
                if not merged:
                    next_queue.append(
                        replace(
                            item,
                            bangumi_id=request.bangumi_id,
                            local_status=request.local_status,
                            local_rating=request.local_rating,
                            private_comment=request.private_comment,
                            status_value=(
                                request.status_value
                                if request.status_value is not None
                                else item.status_value
                            ),
                            rating_value=(
                                request.rating_value
                                if request.rating_value is not None
                                else item.rating_value
                            ),
                        )
                    )
                    merged = True
                continue
            next_queue.append(item)
        if not merged:
            next_queue.append(request)
        self._queue = next_queue

        if self._active_worker is None:
            self._start_next()
        else:
            self.changed.emit()

    def _drop_queued_state_field(self, game_name: str, *, drop_status: bool = False, drop_rating: bool = False) -> None:
        changed = False
        next_queue: list[CommentPublishRequest] = []
        for item in self._queue:
            if item.game_name == game_name and item.action == ACTION_STATE_SYNC:
                new_status = None if drop_status else item.status_value
                new_rating = None if drop_rating else item.rating_value
                if new_status != item.status_value or new_rating != item.rating_value:
                    changed = True
                if new_status is None and new_rating is None:
                    continue
                next_queue.append(replace(item, status_value=new_status, rating_value=new_rating))
            else:
                next_queue.append(item)
        if changed:
            self._queue = next_queue
            self.changed.emit()

    def _start_next(self) -> None:
        if self._active_worker is not None or not self._queue:
            return
        req = self._queue.pop(0)
        worker = self._worker_factory(self._service, req)
        worker.completed.connect(self._on_completed)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        self._active_worker = worker
        self._active_request = req
        self.changed.emit()
        worker.start()

    def _detach_worker(self, worker: Any) -> None:
        for sig_name, slot in (
            ("completed", self._on_completed),
            ("failed", self._on_failed),
        ):
            sig = getattr(worker, sig_name, None)
            if sig is None:
                continue
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _on_worker_finished(self, worker: Any) -> None:
        if self._active_worker is worker:
            self._detach_worker(worker)
            self._active_worker = None
            self._active_request = None
            self.changed.emit()
            self._start_next()

    def _has_newer_for_game(self, game_name: str) -> bool:
        return any(
            item.game_name == game_name and item.action in (ACTION_PUBLISH, ACTION_CLEAR)
            for item in self._queue
        )

    def _enqueue_state_change(
        self,
        game_name: str,
        *,
        status_value: Optional[str] = None,
        rating_value: Optional[int] = None,
    ) -> None:
        clean_game = str(game_name or "").strip()
        if not clean_game:
            return
        if not SettingsService.read(self._settings, _KEY_BGM_AUTO_SYNC) or not self._accounts.bangumi_state().logged_in:
            return
        card = self._game_manager.get_game(clean_game)
        if card is None:
            return
        bangumi_id = str(getattr(card, "bangumi", "") or "").strip()
        if not bangumi_id:
            return

        if status_value is not None and status_value not in BANGUMI_STATUS_TO_TYPE:
            self._drop_queued_state_field(clean_game, drop_status=True)
            return
        if rating_value is not None and int(rating_value) <= 0:
            self._drop_queued_state_field(clean_game, drop_rating=True)
            return

        self._next_request_id += 1
        req = CommentPublishRequest(
            request_id=self._next_request_id,
            game_name=clean_game,
            bangumi_id=bangumi_id,
            action=ACTION_STATE_SYNC,
            local_status=str(getattr(card, "status", "") or ""),
            local_rating=max(0, min(10, int(getattr(card, "my_rating", 0) or 0))),
            private_comment=bool(getattr(card, "private_comment", False)),
            status_value=status_value,
            rating_value=int(rating_value) if rating_value is not None else None,
        )
        self._enqueue_state_sync(req)

    @Slot(str, str)
    def syncStatus(self, game_name: str, status: str) -> None:
        self._enqueue_state_change(game_name, status_value=str(status or "").strip())

    @Slot(str, int)
    def syncRating(self, game_name: str, rating: int) -> None:
        try:
            clamped = max(0, min(10, int(rating or 0)))
        except (TypeError, ValueError):
            clamped = 0
        self._enqueue_state_change(game_name, rating_value=clamped)

    @Slot(str, str, str)
    def publishComment(self, game_name: str, text: str, previous_comment: str = "") -> None:
        clean_text = str(text or "").strip()
        if not clean_text:
            return
        req = self._build_snapshot(game_name, ACTION_PUBLISH, clean_text, previous_comment)
        if req is None:
            return
        if not req.bangumi_id:
            self.toastRequested.emit(self._error_message(AccountErrorKind.NO_ID.value, ACTION_PUBLISH), "warning")
            return
        self._enqueue(req)

    @Slot(str, str)
    def clearComment(self, game_name: str, previous_comment: str) -> None:
        req = self._build_snapshot(game_name, ACTION_CLEAR, "", previous_comment)
        if req is None:
            return
        if not req.bangumi_id:
            self.toastRequested.emit(self._error_message(AccountErrorKind.NO_ID.value, ACTION_CLEAR), "warning")
            return
        self._enqueue(req)

    @Slot(str)
    def confirmStatus(self, status: str) -> None:
        if self._pending_prompt is None or self._prompt_state != OUTCOME_NEEDS_STATUS:
            return
        chosen = str(status or "").strip()
        if chosen not in BANGUMI_STATUS_TO_TYPE:
            return
        pending = self._pending_prompt
        self._clear_prompt(emit=False)
        self._next_request_id += 1
        retry_req = replace(
            pending,
            request_id=self._next_request_id,
            chosen_status=chosen,
        )
        self._enqueue(retry_req)

    @Slot()
    def confirmOverwrite(self) -> None:
        if self._pending_prompt is None or self._prompt_state != OUTCOME_NEEDS_OVERWRITE:
            return
        pending = self._pending_prompt
        expected = self._prompt_remote_comment
        self._clear_prompt(emit=False)
        self._next_request_id += 1
        retry_req = replace(
            pending,
            request_id=self._next_request_id,
            overwrite_confirmed=True,
            expected_remote_comment=expected,
        )
        self._enqueue(retry_req)

    @Slot()
    def cancelPrompt(self) -> None:
        if self._pending_prompt is None:
            return
        self._clear_prompt(emit=True)
        self.toastRequested.emit(
            self._tr("Comment kept locally. You can upload it later from the sync menu."),
            "info",
        )

    def _apply_local_status(self, request: CommentPublishRequest, new_status: str) -> None:
        card = self._game_manager.get_game(request.game_name)
        # 上传期间用户改过状态时以用户的为准
        if card is None or card.status != request.local_status:
            return
        self._game_manager.update_game(request.game_name, {"status": new_status})
        self.localStatusUpdated.emit(request.game_name, new_status)

    def _on_completed(self, request_id: int, result: CommentPublishResult) -> None:
        if self._active_request is None or request_id != self._active_request.request_id:
            return
        req = self._active_request
        outcome = result.outcome

        if outcome == OUTCOME_STATE_SYNCED:
            self.toastRequested.emit(self._tr("Synced to Bangumi."), "success")
            return

        if outcome == OUTCOME_STATE_SKIPPED_NO_STATUS:
            self.toastRequested.emit(
                self._tr("Set a play status first to sync your rating."),
                "info",
            )
            return

        if outcome == OUTCOME_PUBLISHED:
            if result.applied_status:
                self._apply_local_status(req, result.applied_status)
            self.toastRequested.emit(self._tr("Comment uploaded to Bangumi."), "success")
            return

        if outcome == OUTCOME_UNCHANGED:
            if req.action != ACTION_STATE_SYNC:
                self.toastRequested.emit(self._tr("Comment is already up to date on Bangumi."), "success")
            return

        if outcome == OUTCOME_CLEARED:
            self.toastRequested.emit(self._tr("Online Bangumi comment cleared."), "success")
            return

        if outcome == OUTCOME_CLEAR_SKIPPED:
            self.toastRequested.emit(
                self._tr("Online Bangumi comment has changed, so it was not cleared."),
                "info",
            )
            return

        # 队列里已有同游戏更新的请求时，不再弹出旧请求的交互决策
        if self._has_newer_for_game(req.game_name):
            return

        if outcome == OUTCOME_NEEDS_STATUS:
            self._pending_prompt = req
            self._prompt_state = OUTCOME_NEEDS_STATUS
            self._prompt_remote_comment = ""
            self._prompt_reasked = False
            self.changed.emit()
            return

        if outcome == OUTCOME_NEEDS_OVERWRITE:
            self._pending_prompt = req
            self._prompt_state = OUTCOME_NEEDS_OVERWRITE
            self._prompt_remote_comment = result.remote_comment
            self._prompt_reasked = bool(req.overwrite_confirmed)
            self.changed.emit()

    def _on_failed(self, request_id: int, kind: str, action: str) -> None:
        if self._active_request is None or request_id != self._active_request.request_id:
            return
        self.toastRequested.emit(self._error_message(kind, action), "error")

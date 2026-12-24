from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Iterable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core.accounts.collection_sync import PLATFORM_BANGUMI, PLATFORM_VNDB
from core.accounts.errors import AccountErrorKind
from core.game_manager import GameManager
from services.accounts.accounts_service import AccountsService
from services.accounts.record_pull_service import RecordPullDiff, RecordPullPlan, RecordPullService
from services.accounts.workers import RecordPullWorker


class RecordPullModel(QObject):
    """独立拉取 VNDB / Bangumi 线上个人记录的视图模型，注册为 QML 单例 RecordPull。"""

    changed = Signal()
    toastRequested = Signal(str, str)
    recordsApplied = Signal()

    def __init__(
        self,
        *,
        service: Optional[RecordPullService] = None,
        accounts_service: Optional[AccountsService] = None,
        worker_factory: Callable[..., Any] = RecordPullWorker,
        game_manager: Any = GameManager,
        is_game_busy: Optional[Callable[[str], bool]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._accounts = accounts_service if accounts_service is not None else AccountsService()
        self._service = service if service is not None else RecordPullService(self._accounts)
        self._worker_factory = worker_factory
        self._game_manager = game_manager
        self._is_game_busy = is_game_busy

        self._request_id = 0
        self._active_worker: Optional[Any] = None
        self._active_mode = ""
        self._active_platform = ""
        self._active_targets: Optional[list[str]] = None
        self._pending_imported_names: set[str] = set()
        self._pending_manual: list[tuple[str, str]] = []

        self._pending_diffs: list[RecordPullDiff] = []
        self._pending_uncollected = 0
        self._pending_skipped_busy = 0
        self._prompt_items: list[dict[str, Any]] = []
        self._prompt_visible = False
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

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("RecordPullModel", text)

    def _status_label(self, status: str) -> str:
        mapping = {
            "not_started": self._tr("Not Started"),
            "playing": self._tr("Playing"),
            "completed": self._tr("Completed"),
            "on_hold": self._tr("On Hold"),
        }
        return mapping.get(str(status or "not_started"), str(status or "—"))

    def _field_label(self, field: str) -> str:
        mapping = {
            "status": self._tr("Status"),
            "rating": self._tr("Rating"),
            "comment": self._tr("Comment"),
        }
        return mapping.get(field, field)

    def _format_value(self, field: str, val: Any) -> str:
        if field == "status":
            return self._status_label(str(val or ""))
        if field == "rating":
            n = int(val or 0)
            return f"{n} / 10" if n > 0 else self._tr("Unrated")
        text = str(val or "").strip()
        return text if text else "—"

    def _platform_label(self, platform: str) -> str:
        return "Bangumi" if platform == PLATFORM_BANGUMI else "VNDB"

    def _error_message(self, platform: str, kind: str) -> str:
        plat = self._platform_label(platform)
        mapping = {
            AccountErrorKind.NOT_LOGGED_IN.value: self._tr(
                "Please sign in to {platform} first."
            ).format(platform=plat),
            AccountErrorKind.INVALID_TOKEN.value: self._tr(
                "{platform} session expired. Please sign in again."
            ).format(platform=plat),
            AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                "{platform} token is missing required permissions."
            ).format(platform=plat),
            AccountErrorKind.RATE_LIMITED.value: self._tr(
                "Too many requests to {platform}. Please try again later."
            ).format(platform=plat),
            AccountErrorKind.NETWORK.value: self._tr(
                "Network error while pulling records from {platform}."
            ).format(platform=plat),
        }
        return mapping.get(
            kind,
            self._tr("Failed to pull records from {platform}.").format(platform=plat),
        )

    running = Property(bool, lambda self: self._active_worker is not None, notify=changed)
    runningPlatform = Property(str, lambda self: self._active_platform, notify=changed)
    promptVisible = Property(bool, lambda self: self._prompt_visible, notify=changed)
    promptItems = Property("QVariantList", lambda self: list(self._prompt_items), notify=changed)
    promptTitle = Property(
        str,
        lambda self: self._tr("Overwrite Local Records?"),
        notify=changed,
    )
    promptSummary = Property(
        str,
        lambda self: self._tr("{count} game(s) have existing local values that would be overwritten.").format(
            count=len(self._prompt_items)
        ),
        notify=changed,
    )

    def _logged_in(self, platform: str) -> bool:
        if platform == PLATFORM_VNDB:
            return bool(self._accounts.vndb_state().logged_in)
        if platform == PLATFORM_BANGUMI:
            return bool(self._accounts.bangumi_state().logged_in)
        return False

    def _on_game_renamed(self, old_name: str, new_name: str) -> None:
        if not old_name or not new_name or old_name == new_name:
            return
        if old_name in self._pending_imported_names:
            self._pending_imported_names.discard(old_name)
            self._pending_imported_names.add(new_name)
        self._pending_manual = [
            (new_name if n == old_name else n, plat) for n, plat in self._pending_manual
        ]
        if self._active_targets is not None:
            self._active_targets = [new_name if n == old_name else n for n in self._active_targets]
        if self._pending_diffs:
            self._pending_diffs = [
                replace(d, game_name=new_name) if d.game_name == old_name else d
                for d in self._pending_diffs
            ]
            if self._prompt_visible:
                self._prompt_items = self._build_prompt_items(self._pending_diffs)
                self.changed.emit()

    def _build_prompt_items(self, diffs: list[RecordPullDiff]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for diff in diffs:
            if not diff.has_overwrite:
                continue
            changes = [
                {
                    "field": self._field_label(f.field),
                    "localText": self._format_value(f.field, f.local_value),
                    "remoteText": self._format_value(f.field, f.remote_value),
                }
                for f in diff.overwrite_fields
            ]
            items.append(
                {
                    "gameName": diff.game_name,
                    "platform": self._platform_label(diff.platform),
                    "changes": changes,
                }
            )
        return items

    def _start_worker(
        self,
        platforms: list[str],
        *,
        mode: str,
        primary_platform: str,
        target_names: Optional[list[str]],
    ) -> bool:
        if self._active_worker is not None:
            return False
        self._request_id += 1
        req_id = self._request_id
        self._active_mode = mode
        self._active_platform = primary_platform
        self._active_targets = target_names

        worker = self._worker_factory(self._service, req_id, platforms)
        worker.completed.connect(self._on_worker_completed)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        self._active_worker = worker
        self.changed.emit()
        worker.start()
        return True

    def _on_worker_finished(self, worker: Any) -> None:
        if self._active_worker is not worker:
            return
        self._active_worker = None
        self._active_mode = ""
        self._active_platform = ""
        self._active_targets = None
        self.changed.emit()
        self._start_next_pending()

    def _start_next_pending(self) -> None:
        """空闲且无待确认弹窗时，继续处理期间积压的手动匹配与导入拉取。"""
        while self._pending_manual and self._active_worker is None and not self._prompt_visible:
            self.pullForManualMatch(*self._pending_manual.pop(0))
        if self._pending_imported_names and self._active_worker is None and not self._prompt_visible:
            names = sorted(self._pending_imported_names)
            self._pending_imported_names.clear()
            self.pullForImported(names)

    @Slot(str, result=bool)
    def pullPlatform(self, platform: str) -> bool:
        """菜单入口：从指定平台分页拉取全部线上记录并比对本地已关联游戏。"""
        plat = str(platform or "").strip().lower()
        if plat not in (PLATFORM_VNDB, PLATFORM_BANGUMI):
            return False
        if not self._logged_in(plat):
            return False
        if self._active_worker is not None or self._prompt_visible:
            return False
        return self._start_worker([plat], mode="single", primary_platform=plat, target_names=None)

    @Slot(str, str, result=bool)
    def pullForManualMatch(self, game_name: str, platform: str) -> bool:
        """手动匹配得到 ID 后拉取该游戏的记录；正忙时排队。"""
        clean_name = str(game_name or "").strip()
        plat = str(platform or "").strip().lower()
        if not clean_name or plat not in (PLATFORM_VNDB, PLATFORM_BANGUMI):
            return False
        if not self._logged_in(plat):
            return False
        if self._active_worker is not None or self._prompt_visible:
            if (clean_name, plat) not in self._pending_manual:
                self._pending_manual.append((clean_name, plat))
            return True
        return self._start_worker([plat], mode="single", primary_platform=plat, target_names=[clean_name])

    @Slot("QVariantList")
    def pullForImported(self, names: Iterable[str]) -> None:
        """导入整批匹配完成后统一拉取；重复触发合并为一次。"""
        cleaned = {str(n or "").strip() for n in (names or []) if str(n or "").strip()}
        if not cleaned:
            return
        platforms: list[str] = []
        if self._logged_in(PLATFORM_BANGUMI):
            platforms.append(PLATFORM_BANGUMI)
        if self._logged_in(PLATFORM_VNDB):
            platforms.append(PLATFORM_VNDB)
        if not platforms:
            return
        if self._active_worker is not None or self._prompt_visible:
            self._pending_imported_names.update(cleaned)
            return
        self._start_worker(
            platforms,
            mode="imported",
            primary_platform=platforms[0],
            target_names=sorted(cleaned),
        )

    def _on_worker_completed(self, request_id: int, remote_by_platform: dict[str, Any]) -> None:
        if request_id != self._request_id:
            return
        games = self._game_manager.list_games()
        if self._active_mode == "imported":
            plan: RecordPullPlan = self._service.build_plan_imported(
                games,
                self._active_targets or [],
                remote_by_platform,
                is_game_busy=self._is_game_busy,
            )
        else:
            plat = self._active_platform
            plan = self._service.build_plan_single(
                games,
                plat,
                remote_by_platform.get(plat) or {},
                target_names=self._active_targets,
                is_game_busy=self._is_game_busy,
            )

        if plan.overwrite_diffs:
            self._pending_diffs = list(plan.diffs)
            self._pending_uncollected = plan.uncollected_count
            self._pending_skipped_busy = plan.skipped_busy_count
            self._prompt_items = self._build_prompt_items(self._pending_diffs)
            self._prompt_visible = True
            self.changed.emit()
            return

        self._apply_diffs(list(plan.diffs), overwrite=False, uncollected=plan.uncollected_count, skipped_busy=plan.skipped_busy_count)

    def _on_worker_failed(self, request_id: int, platform: str, kind: str) -> None:
        if request_id != self._request_id:
            return
        self.toastRequested.emit(self._error_message(platform, kind), "error")

    def _clear_prompt(self) -> None:
        self._pending_diffs = []
        self._pending_uncollected = 0
        self._pending_skipped_busy = 0
        self._prompt_items = []
        self._prompt_visible = False
        self.changed.emit()

    def _apply_diffs(
        self,
        diffs: list[RecordPullDiff],
        *,
        overwrite: bool,
        uncollected: int,
        skipped_busy: int,
    ) -> None:
        updated = 0
        skipped_changed = 0
        for diff in diffs:
            if self._is_game_busy is not None and self._is_game_busy(diff.game_name):
                skipped_busy += 1
                continue
            card = self._game_manager.get_game(diff.game_name)
            if card is None:
                continue
            updates = self._service.build_apply_updates(card, diff, overwrite=overwrite)
            if updates is None:
                skipped_changed += 1
                continue
            if not updates:
                continue
            self._game_manager.update_game(diff.game_name, updates)
            updated += 1

        if updated > 0:
            self.recordsApplied.emit()

        if updated == 0 and uncollected == 0 and skipped_busy == 0 and skipped_changed == 0:
            self.toastRequested.emit(self._tr("Records are already up to date."), "success")
            return

        parts = [
            self._tr("Updated {updated}, not collected {uncollected}").format(
                updated=updated,
                uncollected=uncollected,
            )
        ]
        if skipped_busy > 0:
            parts.append(self._tr("skipped {count} syncing").format(count=skipped_busy))
        if skipped_changed > 0:
            parts.append(self._tr("skipped {count} changed locally").format(count=skipped_changed))
        self.toastRequested.emit(", ".join(parts), "success" if updated > 0 else "info")

    @Slot()
    def applyOverwrite(self) -> None:
        if not self._prompt_visible:
            return
        diffs = list(self._pending_diffs)
        uncollected = self._pending_uncollected
        skipped_busy = self._pending_skipped_busy
        self._clear_prompt()
        self._apply_diffs(diffs, overwrite=True, uncollected=uncollected, skipped_busy=skipped_busy)
        self._start_next_pending()

    @Slot()
    def applyFillOnly(self) -> None:
        if not self._prompt_visible:
            return
        diffs = list(self._pending_diffs)
        uncollected = self._pending_uncollected
        skipped_busy = self._pending_skipped_busy
        self._clear_prompt()
        self._apply_diffs(diffs, overwrite=False, uncollected=uncollected, skipped_busy=skipped_busy)
        self._start_next_pending()

    @Slot()
    def cancelPrompt(self) -> None:
        if not self._prompt_visible:
            return
        self._clear_prompt()
        self._start_next_pending()

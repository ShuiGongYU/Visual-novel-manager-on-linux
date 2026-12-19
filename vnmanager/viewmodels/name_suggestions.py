import logging
from typing import Any, Optional

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot

from core import config
from core.settings_manager import SettingsManager
from core.steamgrid_manager import SteamGridDbManager
from core.system_utils import SystemUtils
from services.metadata.workers import MetadataSearchWorker
from services.settings_service import SettingsService
from services.workers.steamgrid_workers import SgdbAutocompleteWorker
from services.workers.vndb_workers import VndbSearchWorker

logger = logging.getLogger(__name__)

_VALID_SOURCES = ("vndb", "bangumi", "ymgal", "sgdb", "none")


class NameSuggestionProvider(QObject):
    """游戏名称输入自动补全提供器，复刻 VNDB / SGDB 防抖与本地缓存过滤规则。"""

    sourceChanged = Signal()
    resultsChanged = Signal()
    loadingChanged = Signal()
    apiKeyMissing = Signal()

    def __init__(self, source: str = "vndb", parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._source = source if source in _VALID_SOURCES else "vndb"
        self._results: list[dict[str, Any]] = []
        self._loading = False
        self._current_text = ""

        self._cached_term = ""
        self._cached_raw: list[dict[str, Any]] = []
        self._vndb_has_more = True

        self._current_worker: Optional[Any] = None
        self._retired_workers: set[Any] = set()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._execute_search)

    def get_source(self) -> str:
        return self._source

    def set_source(self, source: str) -> None:
        normalized = source if source in _VALID_SOURCES else "vndb"
        if normalized == self._source:
            return
        self._source = normalized
        self._reset_cache_and_workers()
        self.sourceChanged.emit()

    source = Property(str, get_source, set_source, notify=sourceChanged)

    def get_results(self) -> list[dict[str, Any]]:
        return list(self._results)

    results = Property("QVariantList", get_results, notify=resultsChanged)

    def get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, get_loading, notify=loadingChanged)

    def _set_loading(self, loading: bool) -> None:
        val = bool(loading)
        if val == self._loading:
            return
        self._loading = val
        self.loadingChanged.emit()

    def _set_results(self, items: list[dict[str, Any]]) -> None:
        if items == self._results:
            return
        self._results = items
        self.resultsChanged.emit()

    def _cancel_current_worker(self) -> None:
        if self._current_worker is None:
            return
        if hasattr(self._current_worker, "cancel"):
            self._current_worker.cancel()
        self._retired_workers.add(self._current_worker)
        self._current_worker = None

    def _reset_cache_and_workers(self) -> None:
        self._timer.stop()
        self._cancel_current_worker()
        self._set_loading(False)
        self._cached_term = ""
        self._cached_raw = []
        self._vndb_has_more = True
        self._set_results([])

    def _min_length(self, text: str) -> int:
        if self._source in ("vndb", "bangumi", "ymgal"):
            if SystemUtils.contains_japanese(text) or any("\u4e00" <= ch <= "\u9fff" for ch in text):
                return 1
            return 3
        return 3

    def _try_local_filter(self, text: str) -> Optional[list[dict[str, Any]]]:
        if not self._cached_term:
            return None

        text_lower = text.lower()
        cached_lower = self._cached_term.lower()

        if self._source == "vndb":
            # 仅当上次查询已返回全部结果且当前输入为其前缀扩展时做本地过滤
            if not self._vndb_has_more and text_lower.startswith(cached_lower):
                return [
                    vn
                    for vn in self._cached_raw
                    if text_lower in str(vn.get("title", "")).lower()
                ]
            return None

        if self._source == "sgdb":
            if text_lower.startswith(cached_lower) and self._cached_raw:
                return [
                    game
                    for game in self._cached_raw
                    if text_lower in str(game.get("name", "")).lower()
                ]
            return None

        if self._source in ("bangumi", "ymgal"):
            if text_lower.startswith(cached_lower) and self._cached_raw:
                return [
                    item
                    for item in self._cached_raw
                    if text_lower in str(item.get("title", "")).lower()
                    or text_lower in str(item.get("original_title", "")).lower()
                    or text_lower in str(item.get("cn_title", "")).lower()
                ]
            return None

        return None

    def _format_items(self, raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        formatted: list[dict[str, Any]] = []
        for entry in raw_items:
            local_path = str(entry.get("local_temp_path") or "")
            thumb_url = QUrl.fromLocalFile(local_path).toString() if local_path else ""
            if self._source == "sgdb":
                title = str(entry.get("name") or "")
                item_id = "" if entry.get("id") is None else str(entry.get("id"))
            else:
                title = str(entry.get("title") or "")
                item_id = "" if entry.get("id") is None else str(entry.get("id"))
            formatted.append(
                {
                    "title": title,
                    "id": item_id,
                    "thumbUrl": thumb_url,
                    "data": dict(entry),
                }
            )
        return formatted

    @Slot(str)
    def textEdited(self, text: str) -> None:
        raw_text = text or ""
        self._current_text = raw_text

        if self._source == "none":
            self._timer.stop()
            self._cancel_current_worker()
            self._set_loading(False)
            self._set_results([])
            return

        if len(raw_text) < self._min_length(raw_text):
            self._timer.stop()
            self._cancel_current_worker()
            self._set_loading(False)
            self._set_results([])
            return

        filtered = self._try_local_filter(raw_text)
        if filtered is not None:
            self._timer.stop()
            self._set_results(self._format_items(filtered))
            return

        self._timer.start()

    @Slot(str)
    def searchNow(self, text: str) -> None:
        """跳过最短长度检查与 500ms 防抖，立即发起搜索。"""
        raw_text = text or ""
        self._current_text = raw_text
        self._timer.stop()
        if self._source == "none" or not raw_text.strip():
            self._cancel_current_worker()
            self._set_loading(False)
            self._set_results([])
            return
        self._execute_search(enforce_min_length=False)

    @Slot()
    def clear(self) -> None:
        self._current_text = ""
        self._timer.stop()
        self._cancel_current_worker()
        self._set_loading(False)
        self._set_results([])

    def _execute_search(self, *, enforce_min_length: bool = True) -> None:
        if self._source == "none":
            return

        search_term = self._current_text
        if enforce_min_length and len(search_term) < self._min_length(search_term):
            return

        filtered = self._try_local_filter(search_term)
        if filtered is not None:
            self._set_results(self._format_items(filtered))
            return

        if self._source == "sgdb" and not SteamGridDbManager._get_api_key():
            self._set_loading(False)
            self._set_results([])
            self.apiKeyMissing.emit()
            return

        self._cancel_current_worker()
        self._cached_term = search_term
        self._set_loading(True)

        if self._source == "sgdb":
            worker = SgdbAutocompleteWorker(search_term)
            self._current_worker = worker
            worker.results_ready.connect(
                lambda term, res, w=worker: self._on_sgdb_results(w, term, res)
            )
            worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))
            worker.start()
        elif self._source in ("bangumi", "ymgal"):
            settings = SettingsManager()
            bgm_token = str(
                SettingsService.read(
                    settings,
                    f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}",
                )
                or ""
            )
            timeout_sec = int(
                SettingsService.read(
                    settings,
                    f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TIMEOUT}",
                )
            )
            worker = MetadataSearchWorker(
                self._source,
                search_term,
                bangumi_token=bgm_token,
                timeout_seconds=timeout_sec,
            )
            self._current_worker = worker
            worker.results_ready.connect(
                lambda term, res, w=worker: self._on_sgdb_results(w, term, res)
            )
            worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))
            worker.start()
        else:
            worker = VndbSearchWorker(search_term)
            self._current_worker = worker
            worker.results_ready.connect(
                lambda term, res, more, w=worker: self._on_vndb_results(w, term, res, more)
            )
            worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))
            worker.start()

    def _on_vndb_results(
        self, worker: Any, term: str, results: list, has_more: bool
    ) -> None:
        self._retired_workers.discard(worker)
        if self._current_worker is not worker:
            return
        self._current_worker = None
        self._set_loading(False)

        raw = list(results or [])
        self._cached_raw = raw
        self._cached_term = term
        self._vndb_has_more = bool(has_more)

        if term == self._current_text:
            self._set_results(self._format_items(raw))

    def _on_sgdb_results(self, worker: Any, term: str, results: list) -> None:
        self._retired_workers.discard(worker)
        if self._current_worker is not worker:
            return
        self._current_worker = None
        self._set_loading(False)

        raw = list(results or [])
        self._cached_raw = raw
        self._cached_term = term

        if term == self._current_text:
            self._set_results(self._format_items(raw))

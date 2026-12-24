import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    Property,
    Signal,
    Slot,
)

from core.prefix_backup import format_size
from core.prefix_manager import PrefixManager
from core.prefix_runtime import is_prefix_busy, is_prefix_running
from core.runner_manager import (
    RunnerManagerInterface,
    detect_runner_arch,
    parse_runner_version,
)
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from services.desktop_service import DesktopService
from services.runner_install_service import RunnerInstallService
from services.workers.runner_workers import RunnerReleasesWorker, RunnerSizeWorker
from viewmodels.console_vm import ConsoleSession

logger = logging.getLogger(__name__)


def _runner_key(runner_type: str, folder_name: str) -> str:
    return f"{runner_type}:{folder_name}"


class RunnerDownloadModel(QObject):
    """GitHub Runner 版本列表与分页下载子模型，持有后台拉取线程。"""

    visibleChanged = Signal()
    runnerTypeChanged = Signal()
    pageChanged = Signal()
    loadingChanged = Signal()
    errorChanged = Signal()
    paginationChanged = Signal()
    itemsChanged = Signal()
    selectedIndexChanged = Signal()

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        on_installed: Optional[Any] = None,
        wine_manager: Optional[Any] = None,
        proton_manager: Optional[Any] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._on_installed = on_installed
        self._wine_manager = wine_manager
        self._proton_manager = proton_manager

        self._visible = False
        self._runner_type = "wine"
        self._manager: Any = None
        self._base_dir: Optional[Path] = None
        self._installed_names: set[str] = set()

        self._page = 1
        self._loading = False
        self._error = ""
        self._can_next = False
        self._items: list[dict[str, Any]] = []
        self._selected_index = -1

        self._request_id = 0
        self._active_worker: Optional[RunnerReleasesWorker] = None
        self._retired_workers: set[RunnerReleasesWorker] = set()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("RunnerDownloadModel", text)

    def get_visible(self) -> bool:
        return self._visible

    visible = Property(bool, get_visible, notify=visibleChanged)

    def get_runner_type(self) -> str:
        return self._runner_type

    runnerType = Property(str, get_runner_type, notify=runnerTypeChanged)

    def get_page(self) -> int:
        return self._page

    page = Property(int, get_page, notify=pageChanged)

    def get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, get_loading, notify=loadingChanged)

    def get_error(self) -> str:
        return self._error

    error = Property(str, get_error, notify=errorChanged)

    def get_can_prev(self) -> bool:
        return self._page > 1 and not self._loading

    canPrev = Property(bool, get_can_prev, notify=paginationChanged)

    def get_can_next(self) -> bool:
        return self._can_next and not self._loading

    canNext = Property(bool, get_can_next, notify=paginationChanged)

    def get_items(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._items]

    items = Property("QVariantList", get_items, notify=itemsChanged)

    def get_selected_index(self) -> int:
        return self._selected_index

    selectedIndex = Property(int, get_selected_index, notify=selectedIndexChanged)

    def _scan_installed_names(self, base_dir: Optional[Path]) -> set[str]:
        if base_dir is None or not base_dir.exists():
            return set()
        return {
            d.name
            for d in base_dir.iterdir()
            if d.is_dir() and not d.name.startswith(".") and RunnerManagerInterface.is_runner_valid(d)
        }

    def open(
        self,
        runner_type: str,
        manager: Any,
        base_dir: Path,
        *,
        installed_names: Optional[set[str]] = None,
    ) -> None:
        """打开下载面板并从第 1 页开始异步拉取可用版本。"""
        self._cancel_active_worker()
        self._runner_type = "proton" if runner_type == "proton" else "wine"
        self.runnerTypeChanged.emit()
        self._manager = manager
        self._base_dir = Path(base_dir)
        self._installed_names = (
            set(installed_names)
            if installed_names is not None
            else self._scan_installed_names(self._base_dir)
        )
        self._page = 1
        self.pageChanged.emit()
        self._set_visible(True)
        self._fetch_page()

    @Slot(str)
    def switchType(self, runner_type: str) -> None:
        """在下载弹窗内切换 Wine / Proton 并从第 1 页重新拉取。"""
        next_type = "proton" if runner_type == "proton" else "wine"
        if next_type == self._runner_type:
            return
        manager = self._proton_manager if next_type == "proton" else self._wine_manager
        if manager is None:
            return
        base_dir = (
            manager.PROTON_RUNNER_DIR
            if next_type == "proton"
            else manager.WINE_RUNNERS_PATH
        )
        self.open(next_type, manager, base_dir)

    @Slot()
    def retry(self) -> None:
        """重新拉取当前页发布列表。"""
        if self._loading:
            return
        self._fetch_page()

    def _set_visible(self, visible: bool) -> None:
        val = bool(visible)
        if val == self._visible:
            return
        self._visible = val
        self.visibleChanged.emit()

    def _cancel_active_worker(self) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self._active_worker = None

    def _retire_cleanup(self, worker: RunnerReleasesWorker) -> None:
        self._retired_workers.discard(worker)
        if self._active_worker is worker:
            self._active_worker = None

    def _fetch_page(self) -> None:
        if self._manager is None:
            return
        self._cancel_active_worker()
        self._request_id += 1
        req_id = self._request_id

        self._loading = True
        self.loadingChanged.emit()
        self._error = ""
        self.errorChanged.emit()
        self._can_next = False
        self.paginationChanged.emit()
        if self._items:
            self._items = []
            self.itemsChanged.emit()
        if self._selected_index != -1:
            self._selected_index = -1
            self.selectedIndexChanged.emit()

        worker = RunnerReleasesWorker(self._manager, self._page)
        self._active_worker = worker
        self._retired_workers.add(worker)
        worker.releasesReady.connect(
            lambda page, rels, err, rid=req_id, w=worker: self._on_releases_ready(
                rid, w, page, rels, err
            )
        )
        worker.finished.connect(lambda w=worker: self._retire_cleanup(w))
        worker.start()

    def _is_version_installed(self, tag: str, arch: Optional[str]) -> bool:
        if not tag or not self._installed_names:
            return False
        if self._runner_type == "wine":
            suffix = "amd64-wow64" if arch == "wow64" else "amd64"
            return f"wine-{tag}-{suffix}" in self._installed_names
        return f"{tag}-x86_64" in self._installed_names or tag in self._installed_names

    def _on_releases_ready(
        self,
        req_id: int,
        worker: RunnerReleasesWorker,
        page: int,
        releases: list[dict[str, Any]],
        error_msg: str,
    ) -> None:
        if (
            worker is not self._active_worker
            or req_id != self._request_id
            or page != self._page
            or not self._visible
        ):
            return

        self._loading = False
        self.loadingChanged.emit()

        if error_msg:
            self._error = error_msg
            self.errorChanged.emit()
            self._can_next = False
            self.paginationChanged.emit()
            return

        formatted: list[dict[str, Any]] = []
        for rel in releases or []:
            tag = str(rel.get("tag") or "")
            published_at = str(rel.get("published_at") or "")
            if self._runner_type == "wine":
                if rel.get("has_amd64"):
                    size_bytes = int(rel.get("amd64_size") or 0)
                    formatted.append(
                        {
                            "label": f"{tag} (amd64)",
                            "tag": tag,
                            "arch": "amd64",
                            "release": rel,
                            "publishedAt": published_at,
                            "sizeBytes": size_bytes,
                            "sizeText": format_size(size_bytes) if size_bytes > 0 else "",
                            "installed": self._is_version_installed(tag, "amd64"),
                        }
                    )
                if rel.get("has_wow64"):
                    size_bytes = int(rel.get("wow64_size") or 0)
                    formatted.append(
                        {
                            "label": f"{tag} (wow64)",
                            "tag": tag,
                            "arch": "wow64",
                            "release": rel,
                            "publishedAt": published_at,
                            "sizeBytes": size_bytes,
                            "sizeText": format_size(size_bytes) if size_bytes > 0 else "",
                            "installed": self._is_version_installed(tag, "wow64"),
                        }
                    )
            else:
                size_bytes = int(rel.get("size") or 0)
                formatted.append(
                    {
                        "label": tag,
                        "tag": tag,
                        "arch": None,
                        "release": rel,
                        "publishedAt": published_at,
                        "sizeBytes": size_bytes,
                        "sizeText": format_size(size_bytes) if size_bytes > 0 else "",
                        "installed": self._is_version_installed(tag, None),
                    }
                )

        self._items = formatted
        self.itemsChanged.emit()
        self._can_next = bool(releases)
        self.paginationChanged.emit()

    @Slot()
    def nextPage(self) -> None:
        if not self.get_can_next():
            return
        self._page += 1
        self.pageChanged.emit()
        self._fetch_page()

    @Slot()
    def prevPage(self) -> None:
        if not self.get_can_prev():
            return
        self._page -= 1
        self.pageChanged.emit()
        self._fetch_page()

    @Slot(int)
    def select(self, index: int) -> None:
        idx = int(index)
        if idx < 0 or idx >= len(self._items) or self._items[idx].get("installed"):
            idx = -1
        if idx == self._selected_index:
            return
        self._selected_index = idx
        self.selectedIndexChanged.emit()

    @Slot()
    def confirm(self) -> None:
        """选中版本后关闭下载面板，进入 ConsoleSheet 执行下载与解压。"""
        if self._selected_index < 0 or self._selected_index >= len(self._items):
            return
        chosen = self._items[self._selected_index]
        if chosen.get("installed"):
            return
        release = chosen["release"]
        arch = chosen["arch"]
        tag = chosen["tag"]
        manager = self._manager
        base_dir = self._base_dir
        runner_type = self._runner_type

        self._cancel_active_worker()
        self._set_visible(False)
        if self._console is None or manager is None or base_dir is None:
            return

        title = self._tr("Installing {}: {}").format(runner_type.capitalize(), tag)
        queue = self._console.begin(title)
        RunnerInstallService.enqueue_install(
            queue,
            manager,
            base_dir,
            runner_type,
            release,
            arch=arch,
        )

        def _on_done(_succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_done)
            except (RuntimeError, TypeError):
                pass
            if self._on_installed is not None:
                self._on_installed()

        self._console.finished.connect(_on_done)
        self._console.start()

    @Slot()
    def cancel(self) -> None:
        """关闭下载面板并取消在途版本拉取线程。"""
        self._cancel_active_worker()
        self._set_visible(False)


class RunnersViewModel(QAbstractListModel):
    """已安装 Wine / Proton Runner 合并管理页视图模型。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    UsedByRole = Qt.ItemDataRole.UserRole + 2
    DisplayNameRole = Qt.ItemDataRole.UserRole + 3
    RunnerTypeRole = Qt.ItemDataRole.UserRole + 4
    ArchRole = Qt.ItemDataRole.UserRole + 5
    SizeBytesRole = Qt.ItemDataRole.UserRole + 6
    SizeTextRole = Qt.ItemDataRole.UserRole + 7
    PathRole = Qt.ItemDataRole.UserRole + 8

    filterTypeChanged = Signal()
    searchTextChanged = Signal()
    sortKeyChanged = Signal()
    selectedNameChanged = Signal()
    selectedChanged = Signal()
    countChanged = Signal()
    filteredCountChanged = Signal()
    runnersMutated = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        wine_manager: Optional[RunnerManagerKron4ek] = None,
        proton_manager: Optional[RunnerManagerProtonGE] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._wine_manager = wine_manager or RunnerManagerKron4ek()
        self._proton_manager = proton_manager or RunnerManagerProtonGE()
        self._download = RunnerDownloadModel(
            console=console,
            on_installed=self.refresh,
            wine_manager=self._wine_manager,
            proton_manager=self._proton_manager,
            parent=self,
        )

        self._filter_type = "all"
        self._search_text = ""
        self._sort_key = "newest"
        self._selected_name = ""
        self._selected: dict[str, Any] = {}

        self._all_items: list[dict[str, Any]] = []
        self._items: list[dict[str, Any]] = []
        self._size_cache: dict[str, int] = {}
        self._size_req_id = 0
        self._active_size_worker: Optional[RunnerSizeWorker] = None
        self._retired_size_workers: set[RunnerSizeWorker] = set()

        self._scan()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("RunnersViewModel", text)

    def _manager_for(self, runner_type: str) -> Any:
        return self._proton_manager if runner_type == "proton" else self._wine_manager

    def _base_dir_for(self, runner_type: str) -> Path:
        if runner_type == "proton":
            return self._proton_manager.PROTON_RUNNER_DIR
        return self._wine_manager.WINE_RUNNERS_PATH

    def _cancel_size_worker(self) -> None:
        self._size_req_id += 1
        if self._active_size_worker is not None:
            self._active_size_worker.cancel()
            self._active_size_worker = None

    def _retire_size_worker(self, worker: RunnerSizeWorker) -> None:
        self._retired_size_workers.discard(worker)
        if self._active_size_worker is worker:
            self._active_size_worker = None

    @Slot()
    def cancelBackgroundWork(self) -> None:
        """切页或关闭时取消后台空间统计线程。"""
        self._cancel_size_worker()

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def roleNames(self) -> dict[int, bytes]:
        return {
            self.NameRole: b"name",
            self.UsedByRole: b"usedBy",
            self.DisplayNameRole: b"displayName",
            self.RunnerTypeRole: b"runnerType",
            self.ArchRole: b"arch",
            self.SizeBytesRole: b"sizeBytes",
            self.SizeTextRole: b"sizeText",
            self.PathRole: b"path",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid() or index.row() < 0 or index.row() >= len(self._items):
            return None
        row = self._items[index.row()]
        mapping = {
            self.NameRole: "name",
            self.UsedByRole: "usedBy",
            self.DisplayNameRole: "displayName",
            self.RunnerTypeRole: "runnerType",
            self.ArchRole: "arch",
            self.SizeBytesRole: "sizeBytes",
            self.SizeTextRole: "sizeText",
            self.PathRole: "path",
            Qt.ItemDataRole.DisplayRole: "displayName",
        }
        key = mapping.get(role)
        return row.get(key) if key is not None else None

    def get_filter_type(self) -> str:
        return self._filter_type

    def set_filter_type(self, value: str) -> None:
        next_val = value if value in ("all", "wine", "proton") else "all"
        if next_val == self._filter_type:
            return
        self._filter_type = next_val
        self.filterTypeChanged.emit()
        self._apply_filter()

    filterType = Property(str, get_filter_type, set_filter_type, notify=filterTypeChanged)

    def get_search_text(self) -> str:
        return self._search_text

    def set_search_text(self, value: str) -> None:
        next_val = str(value or "")
        if next_val == self._search_text:
            return
        self._search_text = next_val
        self.searchTextChanged.emit()
        self._apply_filter()

    searchText = Property(str, get_search_text, set_search_text, notify=searchTextChanged)

    def get_sort_key(self) -> str:
        return self._sort_key

    def set_sort_key(self, value: str) -> None:
        next_val = "oldest" if value == "oldest" else "newest"
        if next_val == self._sort_key:
            return
        self._sort_key = next_val
        self.sortKeyChanged.emit()
        self._rebuild_sorted_items()

    sortKey = Property(str, get_sort_key, set_sort_key, notify=sortKeyChanged)

    def get_selected_name(self) -> str:
        return self._selected_name

    selectedName = Property(str, get_selected_name, notify=selectedNameChanged)

    def get_selected(self) -> dict[str, Any]:
        return dict(self._selected)

    selected = Property("QVariantMap", get_selected, notify=selectedChanged)

    def get_count(self) -> int:
        return len(self._all_items)

    count = Property(int, get_count, notify=countChanged)

    def get_filtered_count(self) -> int:
        return len(self._items)

    filteredCount = Property(int, get_filtered_count, notify=filteredCountChanged)

    def get_download(self) -> RunnerDownloadModel:
        return self._download

    download = Property(QObject, get_download, constant=True)

    @Slot()
    def refresh(self) -> None:
        """重新扫描已安装运行器，并在后台计算占用空间。"""
        self._scan()
        self._schedule_size_calculation()

    def _scan(self) -> None:
        prev_count = len(self._all_items)
        prefixes_data = PrefixManager.get_prefix_json()

        usage_by_path: dict[str, list[str]] = {}
        for prefix_name, info in prefixes_data.items():
            raw_runner = str(info.get("runner") or "").strip()
            if not raw_runner:
                continue
            try:
                resolved = str(Path(raw_runner).resolve())
            except OSError:
                resolved = raw_runner
            usage_by_path.setdefault(resolved, []).append(prefix_name)

        scanned: list[dict[str, Any]] = []
        valid_keys: set[str] = set()
        for r_type in ("wine", "proton"):
            base_dir = self._base_dir_for(r_type)
            if not base_dir.exists():
                continue
            for entry in base_dir.iterdir():
                if not entry.is_dir() or entry.name.startswith("."):
                    continue
                if not RunnerManagerInterface.is_runner_valid(entry):
                    continue
                key = _runner_key(r_type, entry.name)
                valid_keys.add(key)
                try:
                    resolved = str(entry.resolve())
                except OSError:
                    resolved = str(entry)
                used_by = usage_by_path.get(resolved, [])
                display_name = f"{entry.name} ({', '.join(used_by)})" if used_by else entry.name
                cached_size = self._size_cache.get(key, -1)
                scanned.append(
                    {
                        "key": key,
                        "name": entry.name,
                        "runnerType": r_type,
                        "arch": detect_runner_arch(entry.name, entry),
                        "path": str(entry),
                        "usedBy": used_by,
                        "displayName": display_name,
                        "sizeBytes": cached_size,
                        "sizeText": format_size(cached_size) if cached_size >= 0 else "",
                    }
                )

        # 清理已不存在运行器的空间缓存
        self._size_cache = {k: v for k, v in self._size_cache.items() if k in valid_keys}
        self._all_items = scanned
        self._rebuild_sorted_items()
        if len(self._all_items) != prev_count:
            self.countChanged.emit()

    def _schedule_size_calculation(self) -> None:
        self._cancel_size_worker()
        pending = [
            (item["key"], item["path"])
            for item in self._all_items
            if item["key"] not in self._size_cache
        ]
        if not pending:
            return
        req_id = self._size_req_id
        worker = RunnerSizeWorker(req_id, pending)
        self._active_size_worker = worker
        self._retired_size_workers.add(worker)
        worker.sizeReady.connect(
            lambda rid, key, size_bytes, w=worker: self._on_size_ready(rid, w, key, size_bytes)
        )
        worker.finished.connect(lambda w=worker: self._retire_size_worker(w))
        worker.start()

    def _on_size_ready(
        self,
        req_id: int,
        worker: RunnerSizeWorker,
        runner_key: str,
        size_bytes: int,
    ) -> None:
        if req_id != self._size_req_id or worker is not self._active_size_worker:
            return
        if size_bytes < 0:
            return
        # 若该运行器在计算期间已被移除，忽略过期结果
        if not any(item["key"] == runner_key for item in self._all_items):
            return
        self._size_cache[runner_key] = size_bytes
        size_text = format_size(size_bytes)

        for item in self._all_items:
            if item["key"] == runner_key:
                item["sizeBytes"] = size_bytes
                item["sizeText"] = size_text
                break

        for row_idx, item in enumerate(self._items):
            if item["key"] == runner_key:
                item["sizeBytes"] = size_bytes
                item["sizeText"] = size_text
                model_idx = self.index(row_idx, 0)
                self.dataChanged.emit(model_idx, model_idx, [self.SizeBytesRole, self.SizeTextRole])
                if self._selected_name == item["name"] and self._selected.get("key") == runner_key:
                    self._selected = dict(item)
                    self.selectedChanged.emit()
                break

    def _rebuild_sorted_items(self) -> None:
        versioned = [item for item in self._all_items if parse_runner_version(item["name"])]
        unversioned = [item for item in self._all_items if not parse_runner_version(item["name"])]
        versioned.sort(
            key=lambda item: (parse_runner_version(item["name"]), item["name"].casefold()),
            reverse=(self._sort_key == "newest"),
        )
        unversioned.sort(key=lambda item: item["name"].casefold())
        self._all_items = versioned + unversioned
        self._apply_filter()

    def _apply_filter(self) -> None:
        prev_filtered = len(self._items)
        query = self._search_text.strip().casefold()
        visible = []
        for item in self._all_items:
            if self._filter_type != "all" and item["runnerType"] != self._filter_type:
                continue
            if query and query not in item["displayName"].casefold():
                continue
            visible.append(item)

        self.beginResetModel()
        self._items = visible
        self.endResetModel()

        if len(self._items) != prev_filtered:
            self.filteredCountChanged.emit()

        visible_names = {item["name"] for item in self._items}
        if self._selected_name and self._selected_name not in visible_names:
            self._set_selected_item(None)
        elif self._selected_name:
            matched = next((item for item in self._items if item["name"] == self._selected_name), None)
            self._set_selected_item(matched)

    def _set_selected_item(self, item: Optional[dict[str, Any]]) -> None:
        next_name = item["name"] if item else ""
        next_payload = dict(item) if item else {}
        name_changed = next_name != self._selected_name
        payload_changed = next_payload != self._selected
        self._selected_name = next_name
        self._selected = next_payload
        if name_changed:
            self.selectedNameChanged.emit()
        if payload_changed:
            self.selectedChanged.emit()

    @Slot(str)
    def select(self, name: str) -> None:
        target = str(name or "")
        if not target:
            self._set_selected_item(None)
            return
        matched = next((item for item in self._items if item["name"] == target), None)
        self._set_selected_item(matched)

    def _find_item(self, name: str, runner_type: str = "") -> Optional[dict[str, Any]]:
        for item in self._all_items:
            if item["name"] == name and (not runner_type or item["runnerType"] == runner_type):
                return item
        return None

    @Slot(str)
    @Slot(str, str)
    def browseRunner(self, name: str, runner_type: str = "") -> None:
        """在系统文件管理器中打开指定运行器目录。"""
        item = self._find_item(str(name or "").strip(), str(runner_type or "").strip())
        if not item:
            return
        try:
            DesktopService.browse_files(item["path"])
        except (ValueError, RuntimeError) as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))

    @Slot(str)
    @Slot(str, str)
    def deleteRunner(self, name: str, runner_type: str = "") -> None:
        """删除指定的已安装 Runner 目录；仅在删除时检查关联容器运行/占用状态。"""
        folder = str(name or "").strip()
        if not folder:
            return
        item = self._find_item(folder, str(runner_type or "").strip())
        if item is None:
            self.refresh()
            return
        resolved_type = item["runnerType"]
        base_dir = self._base_dir_for(resolved_type)

        # 删除前检查关联容器是否正在运行或被占用（不在列表刷新时扫描 /proc）
        prefixes_data = PrefixManager.get_prefix_json()
        target_path = base_dir / folder
        try:
            resolved_target = str(target_path.resolve())
        except OSError:
            resolved_target = str(target_path)

        for prefix_name, info in prefixes_data.items():
            raw_runner = str(info.get("runner") or "").strip()
            if not raw_runner:
                continue
            try:
                matches = str(Path(raw_runner).resolve()) == resolved_target
            except OSError:
                matches = Path(raw_runner).name == folder
            if not matches:
                continue
            prefix_path = str(info.get("path") or "").strip()
            if not prefix_path:
                continue
            if is_prefix_busy(prefix_path):
                self.errorOccurred.emit(
                    self._tr("Error"),
                    self._tr("Cannot delete runner while prefix '%1' is busy with another operation.").replace(
                        "%1", prefix_name
                    ),
                )
                return
            if is_prefix_running(prefix_path):
                self.errorOccurred.emit(
                    self._tr("Error"),
                    self._tr("Cannot delete runner while prefix '%1' is running.").replace(
                        "%1", prefix_name
                    ),
                )
                return

        self._cancel_size_worker()
        try:
            RunnerManagerInterface.delete_runner(base_dir, folder)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return

        self._size_cache.pop(_runner_key(resolved_type, folder), None)
        if self._selected_name == folder:
            self._set_selected_item(None)
        self.refresh()
        self.runnersMutated.emit()

    @Slot()
    def openDownload(self) -> None:
        """打开可用版本下载弹窗（默认使用当前筛选类型或 Wine）。"""
        dl_type = "proton" if self._filter_type == "proton" else "wine"
        self._download.open(
            dl_type,
            self._manager_for(dl_type),
            self._base_dir_for(dl_type),
        )

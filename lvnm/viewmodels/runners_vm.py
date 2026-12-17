import logging
import re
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

from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from services.runner_install_service import RunnerInstallService
from services.workers.runner_workers import RunnerReleasesWorker
from viewmodels.console_vm import ConsoleSession

logger = logging.getLogger(__name__)


def parse_runner_version(display_name: str) -> tuple[int, ...]:
    """解析 Runner 文件夹名中的数字版本号元组，供排序复用。"""
    runner_name = display_name.split(" (", 1)[0]
    match = re.search(r"\d+(?:[._-]\d+)*", runner_name)
    return tuple(int(part) for part in re.split(r"[._-]", match.group())) if match else ()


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
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._on_installed = on_installed

        self._visible = False
        self._runner_type = "wine"
        self._manager: Any = None
        self._base_dir: Optional[Path] = None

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

    def open(self, runner_type: str, manager: Any, base_dir: Path) -> None:
        """打开下载面板并从第 1 页开始异步拉取可用版本。"""
        self._cancel_active_worker()
        self._runner_type = runner_type
        self.runnerTypeChanged.emit()
        self._manager = manager
        self._base_dir = Path(base_dir)
        self._page = 1
        self.pageChanged.emit()
        self._set_visible(True)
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
            if self._runner_type == "wine":
                if rel.get("has_amd64"):
                    formatted.append(
                        {
                            "label": f"{tag} (amd64)",
                            "tag": tag,
                            "arch": "amd64",
                            "release": rel,
                        }
                    )
                if rel.get("has_wow64"):
                    formatted.append(
                        {
                            "label": f"{tag} (wow64)",
                            "tag": tag,
                            "arch": "wow64",
                            "release": rel,
                        }
                    )
            else:
                formatted.append(
                    {
                        "label": tag,
                        "tag": tag,
                        "arch": None,
                        "release": rel,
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
        if idx < 0 or idx >= len(self._items):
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
    """已安装 Wine / Proton Runner 管理页视图模型。"""

    NameRole = Qt.ItemDataRole.UserRole + 1
    UsedByRole = Qt.ItemDataRole.UserRole + 2
    DisplayNameRole = Qt.ItemDataRole.UserRole + 3

    runnerTypeChanged = Signal()
    searchTextChanged = Signal()
    sortKeyChanged = Signal()
    selectedNameChanged = Signal()
    countChanged = Signal()
    filteredCountChanged = Signal()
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
            parent=self,
        )

        self._runner_type = "wine"
        self._search_text = ""
        self._sort_key = "newest"
        self._selected_name = ""

        self._raw_display_names: list[str] = []
        self._all_items: list[dict[str, Any]] = []
        self._items: list[dict[str, Any]] = []

        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("RunnersViewModel", text)

    def _active_manager(self) -> Any:
        return self._wine_manager if self._runner_type == "wine" else self._proton_manager

    def _active_base_dir(self) -> Path:
        if self._runner_type == "wine":
            return self._wine_manager.WINE_RUNNERS_PATH
        return self._proton_manager.PROTON_RUNNER_DIR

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
            Qt.ItemDataRole.DisplayRole: "displayName",
        }
        key = mapping.get(role)
        return row.get(key) if key is not None else None

    def get_runner_type(self) -> str:
        return self._runner_type

    def set_runner_type(self, value: str) -> None:
        next_val = "proton" if value == "proton" else "wine"
        if next_val == self._runner_type:
            return
        self._runner_type = next_val
        self.runnerTypeChanged.emit()
        self.refresh()

    runnerType = Property(str, get_runner_type, set_runner_type, notify=runnerTypeChanged)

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
        """重新扫描当前类型已安装的 Runner 目录与 Prefix 占用情况。"""
        prev_count = len(self._all_items)
        prefixes_data = PrefixManager.get_prefix_json()
        self._raw_display_names = RunnerManagerInterface.get_local_runners(
            self._active_base_dir(),
            prefixes_data,
        )
        self._rebuild_sorted_items()
        if len(self._all_items) != prev_count:
            self.countChanged.emit()

    @staticmethod
    def _split_display_name(display_name: str) -> tuple[str, list[str]]:
        if " (" in display_name and display_name.endswith(")"):
            folder, rest = display_name.split(" (", 1)
            used = [part.strip() for part in rest[:-1].split(",") if part.strip()]
            return folder, used
        return display_name, []

    def _rebuild_sorted_items(self) -> None:
        versions = [(parse_runner_version(name), name) for name in self._raw_display_names]
        versioned = [entry for entry in versions if entry[0]]
        unversioned = [name for version, name in versions if not version]
        versioned.sort(
            key=lambda entry: (entry[0], entry[1].casefold()),
            reverse=(self._sort_key == "newest"),
        )
        ordered = [name for _, name in versioned] + sorted(unversioned, key=str.casefold)

        items: list[dict[str, Any]] = []
        for disp in ordered:
            folder, used_by = self._split_display_name(disp)
            items.append(
                {
                    "name": folder,
                    "usedBy": used_by,
                    "displayName": disp,
                }
            )
        self._all_items = items
        self._apply_filter()

    def _apply_filter(self) -> None:
        prev_filtered = len(self._items)
        query = self._search_text.strip().casefold()
        if query:
            visible = [
                item for item in self._all_items if query in item["displayName"].casefold()
            ]
        else:
            visible = list(self._all_items)

        self.beginResetModel()
        self._items = visible
        self.endResetModel()

        if len(self._items) != prev_filtered:
            self.filteredCountChanged.emit()

        visible_names = {item["name"] for item in self._items}
        if self._selected_name and self._selected_name not in visible_names:
            self._selected_name = ""
            self.selectedNameChanged.emit()

    @Slot(str)
    def select(self, name: str) -> None:
        target = str(name or "")
        if target and target not in {item["name"] for item in self._items}:
            target = ""
        if target == self._selected_name:
            return
        self._selected_name = target
        self.selectedNameChanged.emit()

    @Slot(str)
    def deleteRunner(self, name: str) -> None:
        """删除指定的已安装 Runner 目录。"""
        folder = str(name or "").strip()
        if not folder:
            return
        try:
            RunnerManagerInterface.delete_runner(self._active_base_dir(), folder)
        except RuntimeError as exc:
            self.errorOccurred.emit(self._tr("Error"), str(exc))
            return
        if self._selected_name == folder:
            self._selected_name = ""
            self.selectedNameChanged.emit()
        self.refresh()

    @Slot()
    def openDownload(self) -> None:
        """打开当前类型的可用版本下载弹窗。"""
        self._download.open(
            self._runner_type,
            self._active_manager(),
            self._active_base_dir(),
        )

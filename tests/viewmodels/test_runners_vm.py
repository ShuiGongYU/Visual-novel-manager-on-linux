import json
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from core import config
from core.runner_manager import RunnerManagerInterface
from ui.runner_tab import RunnerSubTab
from viewmodels.console_vm import ConsoleSession
from viewmodels.runners_vm import RunnersViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_runners_vm_version_sort_parity_search_and_delete_error(qapp, monkeypatch):
    names = ["wine-9.2", "custom-alpha", "wine-10.1", "wine-10.0", "backup-runner"]
    for n in names:
        d = config.WINE_RUNNERS_DIR / n
        (d / "bin").mkdir(parents=True)
        (d / "bin" / "wine").touch()

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "vn1": {"name": "vn1", "path": "/tmp/p1", "runner": str(config.WINE_RUNNERS_DIR / "wine-10.0"), "type": "wine"},
            }
        ),
        encoding="utf-8",
    )

    class _DummyMgr:
        WINE_RUNNERS_PATH = config.WINE_RUNNERS_DIR

    sub_tab = RunnerSubTab(_DummyMgr(), config.WINE_RUNNERS_DIR, "wine")
    vm = RunnersViewModel(console=ConsoleSession())

    # 最新版本在前：与 RunnerSubTab._populate_runners 输出顺序一致
    expected_newest = [sub_tab.list_widget.item(i).text() for i in range(sub_tab.list_widget.count())]
    actual_newest = [vm.data(vm.index(i, 0), RunnersViewModel.DisplayNameRole) for i in range(vm.rowCount())]
    assert actual_newest == expected_newest

    # 最旧版本在前（无版本号仍排在末尾按名称升序）
    sub_tab.sort_combo.setCurrentIndex(1)
    vm.set_sort_key("oldest")
    expected_oldest = [sub_tab.list_widget.item(i).text() for i in range(sub_tab.list_widget.count())]
    actual_oldest = [vm.data(vm.index(i, 0), RunnersViewModel.DisplayNameRole) for i in range(vm.rowCount())]
    assert actual_oldest == expected_oldest
    sub_tab.close()

    # 搜索过滤
    vm.set_search_text("vn1")
    assert vm.filteredCount == 1
    assert vm.data(vm.index(0, 0), RunnersViewModel.NameRole) == "wine-10.0"
    vm.set_search_text("")

    # 删除异常转 errorOccurred
    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))
    monkeypatch.setattr(
        RunnerManagerInterface,
        "delete_runner",
        staticmethod(lambda *_args: (_ for _ in ()).throw(RuntimeError("Permission denied"))),
    )
    vm.deleteRunner("wine-10.0")
    assert errors == [("Error", "Permission denied")]


def test_runners_download_model_arch_split_pagination_stale_discard_and_confirm(qapp, tmp_path, monkeypatch):
    class _FakeReleasesWorker(QObject):
        releasesReady = Signal(int, list, str)
        finished = Signal()

        def __init__(self, manager, page):
            super().__init__()
            self.manager = manager
            self.page = page
            self.cancelled = False

        def cancel(self):
            self.cancelled = True

        def start(self):
            pass

    workers: list[_FakeReleasesWorker] = []
    monkeypatch.setattr(
        "viewmodels.runners_vm.RunnerReleasesWorker",
        lambda mgr, page: (workers.append(w := _FakeReleasesWorker(mgr, page)), w)[1],
    )

    installed_tar = tmp_path / "wine-10.0-amd64.tar.xz"
    installed_tar.write_bytes(b"pkg")
    extracted = []

    class _FakeWineMgr:
        WINE_RUNNERS_PATH = config.WINE_RUNNERS_DIR

        def get_runner_download(self, rel, arch, progress_callback=None):
            progress_callback(100)
            return installed_tar

        def extract_tar(self, path, base_dir, tag, compression="gz"):
            extracted.append((tag, compression))
            d = config.WINE_RUNNERS_DIR / f"wine-{tag}-amd64"
            (d / "bin").mkdir(parents=True, exist_ok=True)
            (d / "bin" / "wine").touch()
            return True

    class _FakeProtonMgr:
        PROTON_RUNNER_DIR = config.PROTON_RUNNERS_DIR

    console = ConsoleSession()
    vm = RunnersViewModel(console=console, wine_manager=_FakeWineMgr(), proton_manager=_FakeProtonMgr())

    # Proton 单行、Wine 双架构拆行；翻页取消旧 worker 并丢弃过期页结果
    vm.openDownload()
    dl = vm.download
    assert dl.visible is True
    assert dl.loading is True
    assert len(workers) == 1

    workers[0].releasesReady.emit(
        1,
        [{"tag": "10.0", "has_amd64": True, "has_wow64": True}],
        "",
    )
    assert dl.loading is False
    assert [it["label"] for it in dl.items] == ["10.0 (amd64)", "10.0 (wow64)"]
    assert dl.canNext is True
    assert dl.canPrev is False

    dl.nextPage()
    assert dl.page == 2
    assert workers[0].cancelled is True
    assert len(workers) == 2

    # 来自第 1 页的过期回包被忽略
    workers[0].releasesReady.emit(1, [{"tag": "stale", "has_amd64": True}], "")
    assert dl.loading is True
    assert dl.items == []

    workers[1].releasesReady.emit(
        2,
        [{"tag": "9.9", "has_amd64": False, "has_wow64": True}],
        "",
    )
    assert dl.loading is False
    assert [it["label"] for it in dl.items] == ["9.9 (wow64)"]
    assert dl.canPrev is True

    # 切到 Proton 并确认选中入队下载与解压，完成后刷新列表
    vm.set_runner_type("proton")
    vm.openDownload()
    workers[-1].releasesReady.emit(1, [{"tag": "GE-Proton9-20"}], "")
    assert [it["label"] for it in dl.items] == ["GE-Proton9-20"]

    vm.set_runner_type("wine")
    vm.openDownload()
    workers[-1].releasesReady.emit(
        1,
        [{"tag": "10.0", "has_amd64": True, "has_wow64": False}],
        "",
    )
    dl.select(0)
    dl.confirm()
    assert dl.visible is False
    assert console.visible is True
    assert _wait_until(lambda: console.succeeded is True)
    assert extracted == [("10.0", "xz")]
    assert vm.count == 1

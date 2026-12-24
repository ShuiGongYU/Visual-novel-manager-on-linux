import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal

from core import config
from core.prefix_runtime import prefix_busy
from core.runner_manager import (
    RunnerManagerInterface,
    detect_runner_arch,
    get_directory_size_dedup,
)
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from viewmodels.console_vm import ConsoleSession
from viewmodels.prefixes_vm import PrefixesViewModel
from viewmodels.runners_vm import RunnersViewModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _make_wine(name: str) -> Path:
    d = config.WINE_RUNNERS_DIR / name
    (d / "bin").mkdir(parents=True, exist_ok=True)
    (d / "bin" / "wine").touch()
    return d


def _make_proton(name: str) -> Path:
    d = config.PROTON_RUNNERS_DIR / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "proton").touch()
    return d


def test_detect_runner_arch_and_dedup_directory_size(tmp_path):
    assert detect_runner_arch("wine-10.4-amd64-wow64") == "WoW64"
    assert detect_runner_arch("wine-10.4-amd64") == "x86_64"
    assert detect_runner_arch("GE-Proton10-34-x86_64") == "x86_64"
    assert detect_runner_arch("custom-i686") == "x86"
    assert detect_runner_arch("unknown-runner") == ""

    # 从目录结构推断
    r_x64 = tmp_path / "mystery-64"
    (r_x64 / "lib64" / "wine" / "x86_64-windows").mkdir(parents=True)
    assert detect_runner_arch("mystery-64", r_x64) == "x86_64"

    # 硬链接不重复计数，符号链接不跟随
    base = tmp_path / "sz"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "huge.bin").write_bytes(b"z" * 4096)

    f1 = base / "a.bin"
    f1.write_bytes(b"a" * 1000)
    os.link(f1, base / "a_hardlink.bin")
    os.symlink(outside, base / "link_to_outside")

    assert get_directory_size_dedup(base) == 1000
    assert get_directory_size_dedup(base, lambda: True) == -1


def test_size_is_filled_in_by_real_worker(qapp):
    runner = _make_wine("wine-10.0-amd64")
    (runner / "bin" / "wine").write_bytes(b"x" * 2048)
    vm = RunnersViewModel(console=ConsoleSession())
    vm.select("wine-10.0-amd64")
    vm.refresh()
    assert _wait_until(lambda: vm.selected["sizeBytes"] == 2048)
    assert _wait_until(lambda: not vm._retired_size_workers)


def test_merged_runners_filter_and_async_size_cache_ignores_stale(qapp, monkeypatch):
    _make_wine("wine-10.0-amd64")
    _make_proton("GE-Proton9-20")

    class _FakeSizeWorker(QObject):
        sizeReady = Signal(int, str, int)
        finished = Signal()

        def __init__(self, req_id, targets):
            super().__init__()
            self.req_id = req_id
            self.targets = targets
            self.cancelled = False

        def cancel(self):
            self.cancelled = True

        def start(self):
            pass

    workers: list[_FakeSizeWorker] = []
    monkeypatch.setattr(
        "viewmodels.runners_vm.RunnerSizeWorker",
        lambda rid, targets: (workers.append(w := _FakeSizeWorker(rid, targets)), w)[1],
    )

    vm = RunnersViewModel(console=ConsoleSession())
    assert vm.count == 2
    assert vm.filteredCount == 2
    # 启动时只扫描目录，进入页面刷新后才统计占用空间
    assert workers == []
    vm.refresh()
    assert len(workers) == 1

    # 筛选
    vm.set_filter_type("wine")
    assert vm.filteredCount == 1
    assert vm.data(vm.index(0, 0), RunnersViewModel.RunnerTypeRole) == "wine"

    vm.set_filter_type("proton")
    assert vm.filteredCount == 1
    assert vm.data(vm.index(0, 0), RunnersViewModel.RunnerTypeRole) == "proton"

    vm.set_filter_type("all")
    assert vm.filteredCount == 2

    # 后台空间统计：逐行 dataChanged 更新，不触发 modelReset
    resets = []
    changes = []
    vm.modelReset.connect(lambda: resets.append(True))
    vm.dataChanged.connect(lambda top, bot, roles: changes.append((top.row(), roles)))

    old_worker = workers[-1]
    old_worker.sizeReady.emit(old_worker.req_id, "wine:wine-10.0-amd64", 2048)
    assert resets == []
    assert len(changes) == 1

    # 刷新后旧 worker 回包必须被丢弃
    vm.refresh()
    assert old_worker.cancelled is True
    changes.clear()
    old_worker.sizeReady.emit(old_worker.req_id, "proton:GE-Proton9-20", 99999)
    assert changes == []

    # 仅未缓存的 proton 会重新计算
    latest = workers[-1]
    assert [k for k, _ in latest.targets] == ["proton:GE-Proton9-20"]


def test_download_model_installed_flag_metadata_and_type_switch(qapp, monkeypatch):
    _make_wine("wine-10.0-amd64")
    _make_proton("GE-Proton10-34-x86_64")

    # 验证 releases 解析保留 published_at 和 size（无额外请求）
    monkeypatch.setattr(
        RunnerManagerKron4ek,
        "fetch_json",
        staticmethod(lambda url: [
            {
                "tag_name": "10.0",
                "published_at": "2026-05-01T12:00:00Z",
                "assets": [
                    {"name": "wine-10.0-staging-amd64.tar.xz", "size": 1},
                    {"name": "wine-10.0-amd64.tar.xz", "size": 50 * 1024 * 1024},
                    {"name": "wine-10.0-amd64-wow64.tar.xz", "size": 60 * 1024 * 1024},
                ],
            }
        ]),
    )
    k_rels = RunnerManagerKron4ek().get_runner_all_releases()
    assert k_rels[0]["published_at"] == "2026-05-01"
    assert k_rels[0]["amd64_size"] == 50 * 1024 * 1024

    monkeypatch.setattr(
        RunnerManagerInterface,
        "fetch_json",
        staticmethod(lambda url: [
            {
                "tag_name": "GE-Proton10-34",
                "published_at": "2026-06-02T08:00:00Z",
                "assets": [{"name": "GE-Proton10-34-x86_64.tar.gz", "size": 400 * 1024 * 1024}],
            },
            {"tag_name": "GE-Proton9-1", "assets": []},
        ]),
    )
    p_rels = RunnerManagerProtonGE().get_runner_all_releases()
    assert p_rels[0]["published_at"] == "2026-06-02"
    assert p_rels[0]["size"] == 400 * 1024 * 1024
    assert "published_at" not in p_rels[1]
    assert "size" not in p_rels[1]

    class _FakeReleasesWorker(QObject):
        releasesReady = Signal(int, list, str)
        finished = Signal()

        def __init__(self, mgr, page):
            super().__init__()
            self.mgr = mgr
            self.page = page

        def cancel(self):
            pass

        def start(self):
            pass

    workers: list[_FakeReleasesWorker] = []
    monkeypatch.setattr(
        "viewmodels.runners_vm.RunnerReleasesWorker",
        lambda mgr, page: (workers.append(w := _FakeReleasesWorker(mgr, page)), w)[1],
    )

    vm = RunnersViewModel(console=ConsoleSession())
    vm.openDownload()
    dl = vm.download
    workers[-1].releasesReady.emit(1, k_rels, "")
    assert dl.items[0]["installed"] is True
    assert dl.items[0]["publishedAt"] == "2026-05-01"
    assert dl.items[0]["sizeText"] != ""
    assert dl.items[1]["installed"] is False
    # 已安装版本不可选中
    dl.select(0)
    assert dl.selectedIndex == -1
    dl.select(1)
    assert dl.selectedIndex == 1

    # 弹窗内切到 Proton
    dl.switchType("proton")
    assert dl.runnerType == "proton"
    workers[-1].releasesReady.emit(1, p_rels, "")
    assert dl.items[0]["installed"] is True
    assert dl.items[1]["publishedAt"] == ""
    assert dl.items[1]["sizeText"] == ""


def test_delete_runner_blocks_running_or_busy_and_marks_prefix_missing(qapp, monkeypatch):
    r_dir = _make_wine("wine-10.0-amd64")
    pfx_dir = config.PREFIXES_DIR / "p1"
    pfx_dir.mkdir(parents=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "p1": {
                    "name": "p1",
                    "path": str(pfx_dir),
                    "runner": str(r_dir),
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )

    runners_vm = RunnersViewModel(console=ConsoleSession())
    prefixes_vm = PrefixesViewModel(console=ConsoleSession())
    runners_vm.runnersMutated.connect(prefixes_vm.refresh)

    errors = []
    runners_vm.errorOccurred.connect(lambda t, m: errors.append(m))

    # 1) 运行中拒绝删除
    monkeypatch.setattr("viewmodels.runners_vm.is_prefix_running", lambda path: True)
    runners_vm.deleteRunner("wine-10.0-amd64", "wine")
    assert r_dir.exists()
    assert any("p1" in e and "running" in e.lower() for e in errors)

    # 2) 占用中拒绝删除
    errors.clear()
    monkeypatch.setattr("viewmodels.runners_vm.is_prefix_running", lambda path: False)
    with prefix_busy(pfx_dir, "backup"):
        runners_vm.deleteRunner("wine-10.0-amd64", "wine")
    assert r_dir.exists()
    assert any("p1" in e and "busy" in e.lower() for e in errors)

    # 3) 空闲时允许删除，且关联容器随后标记为运行器已丢失
    errors.clear()
    runners_vm.deleteRunner("wine-10.0-amd64", "wine")
    assert not r_dir.exists()
    assert errors == []
    assert prefixes_vm._all_items[0]["runnerMissing"] is True

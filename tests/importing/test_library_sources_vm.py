import time

from PySide6.QtCore import QCoreApplication, QUrl

from core import config
from core.game_manager import GameManager
from core.importing.models import GameSource
from core.importing.repositories import ScanResultRepository, SourceRepository
from viewmodels.library_sources_vm import (
    LibrarySourceListModel,
    LibrarySourcesViewModel,
)


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _create_game(base_dir, folder_name: str, exe_name: str = "game.exe"):
    game_dir = base_dir / folder_name
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / exe_name
    exe.write_bytes(b"exe")
    return game_dir, exe


def test_library_sources_crud_and_mounted_state(qapp, tmp_path):
    dir_a = tmp_path / "DriveA"
    dir_a.mkdir()
    missing_dir = tmp_path / "MissingDrive"

    vm = LibrarySourcesViewModel()
    errors = []
    vm.errorOccurred.connect(lambda title, msg: errors.append((title, msg)))

    # 1. 无效目录拦截
    assert vm.addSource(str(missing_dir), "Missing") is False
    assert len(errors) == 1
    assert vm.count == 0

    # 2. 通过 file:// URL 正常添加并防重
    file_url = QUrl.fromLocalFile(str(dir_a)).toString()
    assert vm.addSource(file_url, "Drive A", config.NATIVE_PREFIX_NAME, True, True, True, True) is True
    assert vm.count == 1
    assert vm.addSource(str(dir_a), "Duplicate") is False
    assert len(errors) == 2

    model = vm.sources
    idx = model.index(0, 0)
    source_id = model.data(idx, LibrarySourceListModel.SourceIdRole)
    assert model.data(idx, LibrarySourceListModel.NameRole) == "Drive A"
    assert model.data(idx, LibrarySourceListModel.MountedRole) is True
    assert model.data(idx, LibrarySourceListModel.RemovableRole) is True
    assert model.data(idx, LibrarySourceListModel.AutoScanOnStartRole) is True
    assert any(p["name"] == config.NATIVE_PREFIX_NAME for p in vm.availablePrefixes)

    # 3. 拔出目录后实时反映 mounted == False，且触发扫描报错
    dir_a.rmdir()
    assert model.data(idx, LibrarySourceListModel.MountedRole) is False
    vm.scanSource(source_id, False)
    assert len(errors) == 3

    # 4. 更新配置与规则解析
    dir_a.mkdir()
    assert model.data(idx, LibrarySourceListModel.MountedRole) is True
    assert (
        vm.updateSource(
            source_id,
            "Renamed Drive",
            config.NATIVE_PREFIX_NAME,
            False,
            False,
            False,
            False,
            ".exe, .sh",
            "data.xp3",
        )
        is True
    )
    updated = SourceRepository.get_source(source_id)
    assert updated is not None
    assert updated.name == "Renamed Drive"
    assert updated.scan_subfolders is False
    assert updated.should_contain == [".exe", ".sh"]
    assert updated.must_contain == ["data.xp3"]

    # 5. 删除源
    assert vm.removeSource(source_id) is True
    assert vm.count == 0
    assert SourceRepository.get_source(source_id) is None


def test_library_sources_dont_scan_paths_management(qapp, tmp_path):
    lib_dir = tmp_path / "VNLib"
    ignored_dir = lib_dir / "Tools"
    ignored_dir.mkdir(parents=True)

    vm = LibrarySourcesViewModel()
    assert vm.addSource(str(lib_dir), "VNLib", config.NATIVE_PREFIX_NAME) is True
    source_id = vm.sources.data(vm.sources.index(0, 0), LibrarySourceListModel.SourceIdRole)

    assert vm.addDontScanPath(source_id, str(ignored_dir)) is True
    paths = vm.sources.data(vm.sources.index(0, 0), LibrarySourceListModel.DontScanPathsRole)
    assert len(paths) == 1

    assert vm.removeDontScanPath(source_id, str(ignored_dir)) is True
    paths_after = vm.sources.data(vm.sources.index(0, 0), LibrarySourceListModel.DontScanPathsRole)
    assert paths_after == []


def test_library_sources_startup_scan_and_preview_mode(qapp, tmp_path):
    lib_startup_1 = tmp_path / "Startup1"
    lib_startup_2 = tmp_path / "Startup2"
    lib_manual = tmp_path / "Manual"
    lib_unmounted = tmp_path / "Unmounted"

    _create_game(lib_startup_1, "GameAlpha")
    _create_game(lib_startup_2, "GameBeta")
    _create_game(lib_manual, "GameGamma")

    SourceRepository.upsert_source(
        GameSource(
            id="s1",
            name="Startup 1",
            path=str(lib_startup_1),
            default_prefix=config.NATIVE_PREFIX_NAME,
            auto_scan_on_start=True,
            save_local_meta=False,
        )
    )
    SourceRepository.upsert_source(
        GameSource(
            id="s2",
            name="Startup 2",
            path=str(lib_startup_2),
            default_prefix=config.NATIVE_PREFIX_NAME,
            auto_scan_on_start=True,
            save_local_meta=False,
        )
    )
    SourceRepository.upsert_source(
        GameSource(
            id="s3",
            name="Manual",
            path=str(lib_manual),
            default_prefix=config.NATIVE_PREFIX_NAME,
            auto_scan_on_start=False,
            save_local_meta=False,
        )
    )
    SourceRepository.upsert_source(
        GameSource(
            id="s4",
            name="Unmounted",
            path=str(lib_unmounted),
            default_prefix=config.NATIVE_PREFIX_NAME,
            auto_scan_on_start=True,
        )
    )

    vm = LibrarySourcesViewModel()
    completed_ids = []
    previews = []
    vm.scanCompleted.connect(completed_ids.append)
    vm.previewReady.connect(lambda sid, cands: previews.append((sid, cands)))

    vm.scanStartupSources()
    assert _wait_until(lambda: len(completed_ids) == 2 and vm.scanning is False)

    assert set(completed_ids) == {"s1", "s2"}
    assert GameManager.get_game("GameAlpha") is not None
    assert GameManager.get_game("GameBeta") is not None
    assert GameManager.get_game("GameGamma") is None
    # 启动自动导入模式不弹出预览页
    assert previews == []
    assert ScanResultRepository.get_result("s1") is not None
    assert ScanResultRepository.get_result("s2") is not None

    # 手动预览模式扫描 s3 -> 发射 previewReady 且不自动入库
    vm.scanSource("s3", auto_import=False)
    assert _wait_until(lambda: len(previews) == 1 and vm.scanning is False)
    assert previews[0][0] == "s3"
    assert [c.clean_name for c in previews[0][1]] == ["GameGamma"]
    assert GameManager.get_game("GameGamma") is None

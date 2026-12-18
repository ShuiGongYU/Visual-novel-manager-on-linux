import time

from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.importing.models import GameSource, SourceType
from core.importing.repositories import ScanResultRepository, SourceRepository
from services.importing.import_pipeline import ImportOptions
from services.importing.source_scan_service import SourceScanService


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _create_game_dir(base_dir, folder_name: str, exe_name: str = "game.exe"):
    game_dir = base_dir / folder_name
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / exe_name
    exe.write_bytes(b"exe")
    return game_dir, exe


def test_source_scan_service_preview_classification_and_persistence(qapp, tmp_path):
    lib_root = tmp_path / "vn_library"
    _, existing_exe = _create_game_dir(lib_root, "ExistingVN")
    _create_game_dir(lib_root, "ConflictNameVN")
    _create_game_dir(lib_root, "BrandNewVN")

    # 库中已有：同路径 ExistingVN；以及与 ConflictNameVN 同名但不同路径的条目
    other_exe = tmp_path / "other" / "ConflictNameVN.exe"
    other_exe.parent.mkdir(parents=True, exist_ok=True)
    other_exe.write_bytes(b"exe")

    GameManager.add_game(str(existing_exe), "ExistingVN", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game(str(other_exe), "ConflictNameVN", config.NATIVE_PREFIX_NAME, "")

    source = GameSource(
        id="src-preview",
        name="My VN Library",
        path=str(lib_root),
        source_type=SourceType.LOCAL_FOLDER,
        default_prefix=config.NATIVE_PREFIX_NAME,
    )
    SourceRepository.upsert_source(source)

    svc = SourceScanService()
    progress_events = []
    found_candidates = []
    completed_results = []
    running_states = []

    svc.progressChanged.connect(lambda p, done, total: progress_events.append((p, done, total)))
    svc.candidateFound.connect(found_candidates.append)
    svc.scanCompleted.connect(completed_results.append)
    svc.runningChanged.connect(running_states.append)

    svc.scan_source(source, auto_import=False)
    assert _wait_until(lambda: len(completed_results) == 1 and svc.running is False)

    assert running_states == [True, False]
    assert len(progress_events) >= 3

    result = completed_results[0]
    assert result.existing_count == 1
    assert result.conflict_count == 1
    assert result.skipped_count == 1
    assert result.success_count == 0
    assert {c.clean_name for c in found_candidates} == {"ConflictNameVN", "BrandNewVN"}
    # 预览模式不自动入库 BrandNewVN
    assert GameManager.get_game("BrandNewVN") is None

    # 已持久化扫描结果并更新 source.last_scanned
    saved_result = ScanResultRepository.get_result("src-preview")
    assert saved_result is not None
    assert saved_result.existing_count == 1
    assert saved_result.conflict_count == 1

    saved_source = SourceRepository.get_source("src-preview")
    assert saved_source is not None
    assert saved_source.last_scanned == result.scan_time


def test_source_scan_service_auto_import_and_prefix_requirement(qapp, tmp_path):
    lib_root = tmp_path / "auto_library"
    _create_game_dir(lib_root, "AutoGame")

    # 1. 未绑定可用 Prefix 时，auto_import 应记为 FAILED
    src_no_prefix = GameSource(
        id="src-no-pfx",
        name="No Prefix Source",
        path=str(lib_root),
        default_prefix="",
    )
    svc = SourceScanService()
    results_no_pfx = []
    svc.scanCompleted.connect(results_no_pfx.append)
    svc.scan_source(
        src_no_prefix,
        auto_import=True,
        default_options=ImportOptions(auto_fetch_metadata=False, save_local_meta=False),
    )
    assert _wait_until(lambda: len(results_no_pfx) == 1)
    assert results_no_pfx[0].failed_count == 1
    assert results_no_pfx[0].success_count == 0
    assert GameManager.get_game("AutoGame") is None

    # 2. 绑定虚拟 Prefix (Native) 时自动入库成功
    src_native = GameSource(
        id="src-native",
        name="Native Source",
        path=str(lib_root),
        default_prefix=config.NATIVE_PREFIX_NAME,
    )
    results_native = []
    svc2 = SourceScanService()
    svc2.scanCompleted.connect(results_native.append)
    svc2.scan_source(
        src_native,
        auto_import=True,
        default_options=ImportOptions(auto_fetch_metadata=False, save_local_meta=True),
    )
    assert _wait_until(lambda: len(results_native) == 1)
    assert results_native[0].success_count == 1
    card = GameManager.get_game("AutoGame")
    assert card is not None
    assert card.prefix == config.NATIVE_PREFIX_NAME
    assert (lib_root / "AutoGame" / ".vnmanager" / "meta.json").is_file()


def test_source_scan_service_cancel_aborts_without_saving_result(qapp, tmp_path, monkeypatch):
    lib_root = tmp_path / "cancel_library"
    _create_game_dir(lib_root, "GameOne")
    _create_game_dir(lib_root, "GameTwo")

    source = GameSource(
        id="src-cancel",
        name="Cancel Source",
        path=str(lib_root),
        default_prefix=config.NATIVE_PREFIX_NAME,
    )
    SourceRepository.upsert_source(source)

    svc = SourceScanService()
    completed = []
    failed = []
    svc.scanCompleted.connect(completed.append)
    svc.scanFailed.connect(failed.append)

    # 在冲突检查第一项时触发取消，确保中途取消能打断扫描循环
    from services.importing import source_scan_service as sss_mod

    orig_check = sss_mod.GameImportPipeline.check_conflict

    def _cancelling_check(cand):
        svc.cancel()
        return orig_check(cand)

    monkeypatch.setattr(sss_mod.GameImportPipeline, "check_conflict", staticmethod(_cancelling_check))

    svc.scan_source(source, auto_import=False)
    assert _wait_until(lambda: len(failed) == 1 and svc.running is False)

    assert completed == []
    assert "cancel" in failed[0].lower()
    assert ScanResultRepository.get_result("src-cancel") is None
    assert SourceRepository.get_source("src-cancel").last_scanned == ""

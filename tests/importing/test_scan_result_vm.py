from core import config
from core.game_manager import GameManager
from core.importing.models import (
    GameSource,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
)
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.importing.scanners.base import normalize_path
from viewmodels.scan_result_vm import ScanResultListModel, ScanResultViewModel


def _make_exe(base_dir, folder_name: str, exe_name: str = "game.exe"):
    game_dir = base_dir / folder_name
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / exe_name
    exe.write_bytes(b"exe")
    return game_dir, exe


def test_scan_result_vm_filter_ignore_conflict_and_retry(qapp, tmp_path):
    lib_dir = tmp_path / "Library"
    existing_dir, existing_exe = _make_exe(lib_dir, "ExistingVN")
    conflict_dir, conflict_exe = _make_exe(lib_dir, "ConflictVN")
    failed_dir, failed_exe = _make_exe(lib_dir, "FailedVN")
    noise_dir, noise_exe = _make_exe(lib_dir, "NoiseTools")

    # 预先入库一个同名冲突项
    other_exe = tmp_path / "Other" / "ConflictVN.exe"
    other_exe.parent.mkdir(parents=True, exist_ok=True)
    other_exe.write_bytes(b"exe")
    GameManager.add_game(str(other_exe), "ConflictVN", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game(str(existing_exe), "ExistingVN", config.NATIVE_PREFIX_NAME, "")

    SourceRepository.upsert_source(
        GameSource(
            id="src-main",
            name="Main Library",
            path=str(lib_dir),
            default_prefix=config.NATIVE_PREFIX_NAME,
            save_local_meta=False,
        )
    )
    ScanResultRepository.save_result(
        ScanResult(
            source_id="src-old",
            source_name="Old Source",
            scan_time="2026-12-01 10:00:00",
            items=[
                ScanResultItem(
                    path="/old/a.exe",
                    status=ScanItemStatus.SUCCESS,
                    game_name="OldGame",
                )
            ],
        )
    )
    ScanResultRepository.save_result(
        ScanResult(
            source_id="src-main",
            source_name="Main Library",
            scan_time="2026-12-10 12:00:00",
            items=[
                ScanResultItem(
                    path=str(existing_exe),
                    status=ScanItemStatus.ALREADY_EXISTS,
                    game_name="ExistingVN",
                    related_game_name="ExistingVN",
                ),
                ScanResultItem(
                    path=str(conflict_exe),
                    status=ScanItemStatus.REQUIRES_CONFIRMATION,
                    game_name="ConflictVN",
                    related_game_name="ConflictVN",
                ),
                ScanResultItem(
                    path=str(failed_exe),
                    status=ScanItemStatus.FAILED,
                    game_name="FailedVN",
                    message="Missing prefix",
                ),
                ScanResultItem(
                    path=str(noise_exe),
                    status=ScanItemStatus.SKIPPED,
                    game_name="NoiseTools",
                ),
            ],
        )
    )

    vm = ScanResultViewModel()
    resolved_count = []
    errors = []
    vm.itemResolved.connect(lambda: resolved_count.append(1))
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    # 1. openLatest 选中时间最新的报告
    assert vm.openLatest() is True
    assert vm.opened is True
    assert vm.sourceId == "src-main"
    assert vm.totalCount == 4
    assert vm.existingCount == 1
    assert vm.conflictCount == 1
    assert vm.failedCount == 1
    assert vm.skippedCount == 1

    # 2. 状态过滤
    vm.filterStatus = ScanItemStatus.REQUIRES_CONFIRMATION
    assert vm.items.rowCount() == 1
    assert (
        vm.items.data(vm.items.index(0, 0), ScanResultListModel.GameNameRole)
        == "ConflictVN"
    )
    vm.filterStatus = "all"
    assert vm.items.rowCount() == 4

    # 3. 误识别目录加入 dont_scan_paths 并标记为 skipped
    assert vm.ignorePath(str(noise_exe)) is True
    src = SourceRepository.get_source("src-main")
    assert src is not None
    assert normalize_path(noise_dir) in {normalize_path(p) for p in src.dont_scan_paths}
    assert len(resolved_count) == 1

    # 4. 冲突重命名解决：重命名为已有名称失败，重命名为新名称成功入库
    assert vm.resolveConflictWithNewName(str(conflict_exe), "ConflictVN") is False
    assert len(errors) == 1
    assert (
        vm.resolveConflictWithNewName(
            str(conflict_exe), "ConflictVN (Steam)", config.NATIVE_PREFIX_NAME
        )
        is True
    )
    assert GameManager.get_game("ConflictVN (Steam)") is not None
    assert vm.conflictCount == 0
    assert vm.successCount == 1

    # 5. 失败重试（使用源默认或显式 Prefix）
    assert vm.retryFailedItem(str(failed_exe), config.NATIVE_PREFIX_NAME) is True
    assert GameManager.get_game("FailedVN") is not None
    assert vm.failedCount == 0
    assert vm.successCount == 2

    # 持久化校验
    persisted = ScanResultRepository.get_result("src-main")
    assert persisted is not None
    assert persisted.success_count == 2
    assert persisted.conflict_count == 0
    assert persisted.failed_count == 0

    vm.close()
    assert vm.opened is False


def test_scan_result_vm_missing_source_and_retry_without_prefix(qapp, tmp_path):
    vm = ScanResultViewModel()
    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    assert vm.openForSource("non-existent") is False
    assert len(errors) == 1

    lib_dir = tmp_path / "NoPfxLib"
    _, exe = _make_exe(lib_dir, "OrphanGame")
    SourceRepository.upsert_source(
        GameSource(
            id="src-nopfx",
            name="No Prefix",
            path=str(lib_dir),
            default_prefix="",
        )
    )
    ScanResultRepository.save_result(
        ScanResult(
            source_id="src-nopfx",
            source_name="No Prefix",
            scan_time="2026-12-12 09:00:00",
            items=[
                ScanResultItem(
                    path=str(exe),
                    status=ScanItemStatus.FAILED,
                    game_name="OrphanGame",
                )
            ],
        )
    )

    assert vm.openForSource("src-nopfx") is True
    assert vm.retryFailedItem(str(exe)) is False
    assert vm.failedCount == 1
    assert GameManager.get_game("OrphanGame") is None

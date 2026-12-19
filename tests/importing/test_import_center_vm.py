import json
import time

from PySide6.QtCore import QCoreApplication, QUrl

from core import config
from core.game_manager import GameManager
from core.importing.repositories import ScanResultRepository
from core.model.game_card import GameCard
from core.settings_manager import SettingsManager
from services.importing.import_pipeline import GameImportPipeline
from viewmodels.import_center_vm import ImportCandidateListModel, ImportCenterViewModel


def _wait_until(predicate, timeout_ms: int = 4000) -> bool:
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


def _seed_prefix(name: str = "SharedWine") -> None:
    pfx_dir = config.PREFIXES_DIR / name
    pfx_dir.mkdir(parents=True, exist_ok=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                name: {
                    "name": name,
                    "path": str(pfx_dir),
                    "runner": "/runners/wine",
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )


def test_import_center_scan_existing_disabled_and_background_import(
    qapp, tmp_path, monkeypatch
):
    _seed_prefix("SharedWine")
    monkeypatch.setattr(GameImportPipeline, "trigger_auto_metadata", lambda *a, **kw: None)

    lib_root = tmp_path / "LibraryRoot"
    _, existing_exe = _create_game_dir(lib_root, "ExistingVN")
    _create_game_dir(lib_root, "NewVN1")
    _create_game_dir(lib_root, "NewVN2")

    GameManager.add_game(str(existing_exe), "ExistingVN", "SharedWine", "")

    vm = ImportCenterViewModel()
    finished = []
    vm.importFinished.connect(finished.append)

    assert vm.scanAdHocFolder(QUrl.fromLocalFile(str(lib_root)).toString()) is True
    assert vm.opened is True
    assert _wait_until(lambda: not vm.scanning)
    assert vm.batchCount == 3
    assert vm.batchSelectableCount == 2
    assert vm.batchSelectedCount == 2

    model = vm.batchCandidates
    by_name = {
        model.data(model.index(i, 0), ImportCandidateListModel.CleanNameRole): i
        for i in range(model.rowCount())
    }
    existing_idx = by_name["ExistingVN"]
    assert model.data(model.index(existing_idx, 0), ImportCandidateListModel.InLibraryRole) is True
    assert model.data(model.index(existing_idx, 0), ImportCandidateListModel.SelectedRole) is False

    # 已在库中的条目不允许手动勾选
    vm.setBatchItemSelected(existing_idx, True)
    assert model.data(model.index(existing_idx, 0), ImportCandidateListModel.SelectedRole) is False

    # 未选容器时应阻止导入
    vm.batchDefaultPrefix = ""
    vm.startBatchImport()
    assert vm.opened is True
    assert vm.importing is False
    assert vm.errorText != ""

    # 选定容器后记住选择，点导入立即关闭弹窗并在后台入库
    vm.batchDefaultPrefix = "SharedWine"
    assert SettingsManager().get(config.USER_CONF_LAST_IMPORT_PREFIX) == "SharedWine"

    vm.startBatchImport()
    assert vm.opened is False
    assert _wait_until(lambda: len(finished) == 1 and vm.importing is False)

    assert GameManager.get_game("NewVN1") is not None
    assert GameManager.get_game("NewVN2") is not None
    assert GameManager.get_game("NewVN1").prefix == "SharedWine"
    assert vm.importResultVisible is True
    assert vm.importSucceededCount == 2
    assert vm.importSkippedCount == 1
    assert ScanResultRepository.get_result("adhoc_batch") is not None

    # 展开详情应停止自动隐藏计时器，手动 dismiss 后隐藏
    vm.toggleImportDetailsExpanded()
    assert vm.importDetailsExpanded is True
    vm.dismissImportResult()
    assert vm.importResultVisible is False


def test_import_center_manual_add_exe_and_json_strips_risky_fields(
    qapp, tmp_path, monkeypatch
):
    _seed_prefix("SharedWine")
    monkeypatch.setattr(GameImportPipeline, "trigger_auto_metadata", lambda *a, **kw: None)

    _, exe1 = _create_game_dir(tmp_path, "SingleGame", "start.exe")
    _, exe2 = _create_game_dir(tmp_path, "JsonGame", "play.exe")

    bundle_file = tmp_path / "bundle.json"
    bundle_file.write_text(
        json.dumps(
            {
                "game": {
                    "name": "JsonVN",
                    "path": str(exe2),
                    "vndb": "v999",
                    "pre_launch_script": "/tmp/evil.sh",
                    "registry_path": "/tmp/evil.reg",
                }
            }
        ),
        encoding="utf-8",
    )

    _, exe3 = _create_game_dir(tmp_path, "CleanJsonGame", "play.exe")
    clean_bundle = tmp_path / "clean_bundle.json"
    clean_bundle.write_text(
        json.dumps(
            {
                "game": {
                    "name": "CleanJsonVN",
                    "path": str(exe3),
                    "vndb": "v1000",
                }
            }
        ),
        encoding="utf-8",
    )

    vm = ImportCenterViewModel()
    vm.batchDefaultPrefix = "SharedWine"
    assert vm.addSingleExecutable(QUrl.fromLocalFile(str(exe1)).toString()) is True
    assert vm.addBundleFile(QUrl.fromLocalFile(str(bundle_file)).toString()) is True
    assert vm.addBundleFile(QUrl.fromLocalFile(str(clean_bundle)).toString()) is True
    assert vm.batchCount == 3
    assert vm.batchSelectedCount == 3

    finished = []
    vm.importFinished.connect(finished.append)
    vm.startBatchImport()
    assert _wait_until(lambda: len(finished) == 1 and vm.importing is False)

    saved_single = GameManager.get_game("SingleGame")
    saved_risky = GameManager.get_game("JsonVN")
    saved_clean = GameManager.get_game("CleanJsonVN")
    assert saved_single is not None
    # 高风险字段默认不放行，JsonVN 应被拦截在失败详情中
    assert saved_risky is None
    assert vm.importIssueCount == 1
    assert saved_clean is not None
    assert (tmp_path / "CleanJsonGame" / ".vnmanager" / "meta.json").is_file()


def test_import_center_remembers_last_prefix_on_recreate(qapp, tmp_path):
    _seed_prefix("RememberedPfx")
    vm1 = ImportCenterViewModel()
    vm1.batchDefaultPrefix = "RememberedPfx"

    vm2 = ImportCenterViewModel()
    assert vm2.batchDefaultPrefix == "RememberedPfx"


def test_import_center_incremental_append_keeps_rows_and_close_cancels_scan(
    qapp, tmp_path, monkeypatch
):
    from core.importing.models import ImportCandidate, SourceType
    from services.importing.import_pipeline import ImportConflictKind

    vm = ImportCenterViewModel()
    model = vm.batchCandidates

    def _candidate(name: str) -> ImportCandidate:
        return ImportCandidate(
            source_id="adhoc",
            source_type=SourceType.LOCAL_FOLDER,
            root_dir=str(tmp_path / name),
            executable_path=str(tmp_path / name / "game.exe"),
            raw_name=name,
            clean_name=name,
        )

    c1, c2 = _candidate("ZGame"), _candidate("AGame")
    assert model.append_candidates([(c1, str(ImportConflictKind.NONE), "")]) == 1
    assert model.set_selected(0, False) is True

    # 追加不重排已有行，已有勾选状态保持；重复路径被忽略
    assert model.append_candidates([(c2, str(ImportConflictKind.NONE), "")]) == 1
    assert model.append_candidates([(c1, str(ImportConflictKind.NONE), "")]) == 0
    assert model.rowCount() == 2
    assert model.data(model.index(0, 0), ImportCandidateListModel.CleanNameRole) == "ZGame"
    assert model.data(model.index(0, 0), ImportCandidateListModel.SelectedRole) is False

    # 扫描结束后统一按名称排序
    model.sort_after_scan()
    assert model.data(model.index(0, 0), ImportCandidateListModel.CleanNameRole) == "AGame"

    cancel_calls = []
    monkeypatch.setattr(vm._adhoc_scan_service, "cancel", lambda: cancel_calls.append(True))
    vm._set_scanning(True)
    vm._set_opened(True)
    vm.close()
    assert cancel_calls == [True]
    assert vm.opened is False
    vm._set_scanning(False)


def test_import_center_drop_scans_in_background_and_skips_import_while_scanning(
    qapp, tmp_path
):
    multi_root = tmp_path / "Multi"
    _create_game_dir(multi_root, "DropOne")
    _create_game_dir(multi_root, "DropTwo")
    _, solo_exe = _create_game_dir(tmp_path, "Solo", "solo.exe")

    vm = ImportCenterViewModel()
    assert vm.handleDroppedUrls([str(multi_root)]) is True
    assert vm.scanning is True
    vm.startBatchImport()
    assert vm.importing is False
    assert _wait_until(lambda: not vm.scanning)
    assert vm.batchCount == 2
    assert vm.batchSelectedCount == 2

    assert vm.handleDroppedUrls([str(solo_exe)]) is True
    assert _wait_until(lambda: not vm.scanning)
    assert vm.batchCount == 1


def test_import_center_open_folder_import_opens_and_requests_picker(qapp, tmp_path):
    vm = ImportCenterViewModel()
    picker_requests = []
    vm.folderPickerRequested.connect(lambda: picker_requests.append(True))

    vm.openFolderImport()

    assert vm.opened is True
    assert picker_requests == [True]
    vm.close()


def test_import_center_add_library_and_scan_registers_once_and_handles_errors(qapp, tmp_path):
    from PySide6.QtCore import QUrl
    from core.importing.repositories import SourceRepository

    lib_dir = tmp_path / "MyLibrary"
    (lib_dir / "GameA").mkdir(parents=True)
    (lib_dir / "GameA" / "game.exe").write_bytes(b"exe")

    vm = ImportCenterViewModel()
    source_signals = []
    toasts = []
    errors = []
    picker_requests = []
    vm.sourcesChanged.connect(lambda: source_signals.append(True))
    vm.toastRequested.connect(lambda text, kind: toasts.append((text, kind)))
    vm.errorOccurred.connect(lambda title, msg: errors.append((title, msg)))
    vm.libraryPickerRequested.connect(lambda: picker_requests.append(True))

    vm.openAddLibrary()
    assert picker_requests == [True]

    # 1. 不存在的目录给出错误提示且不登记
    assert vm.addLibraryAndScan(QUrl.fromLocalFile(str(tmp_path / "missing")).toString()) is False
    assert len(errors) == 1
    assert SourceRepository.list_sources() == []

    # 2. 首次添加登记常驻目录并扫描
    folder_url = QUrl.fromLocalFile(str(lib_dir)).toString()
    assert vm.addLibraryAndScan(folder_url) is True
    assert _wait_until(lambda: not vm.scanning)
    sources = SourceRepository.list_sources()
    assert len(sources) == 1
    assert sources[0].name == "MyLibrary"
    assert len(source_signals) == 1
    assert toasts[-1][1] == "success"
    assert vm.batchCount == 1

    # 3. 再次选择同目录不重复登记，复用并提示 info
    assert vm.addLibraryAndScan(str(lib_dir) + "/") is True
    assert _wait_until(lambda: not vm.scanning)
    assert len(SourceRepository.list_sources()) == 1
    assert len(source_signals) == 1
    assert toasts[-1][1] == "info"
    vm.close()

import json
import time

from PySide6.QtCore import QCoreApplication, QUrl

from core import config
from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.importing.repositories import ScanResultRepository
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from viewmodels.console_vm import ConsoleSession
from viewmodels.import_center_vm import (
    BUNDLE_PREFIX_SENTINEL,
    ImportCandidateListModel,
    ImportCenterViewModel,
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


def _create_game_dir(base_dir, folder_name: str, exe_name: str = "game.exe"):
    game_dir = base_dir / folder_name
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / exe_name
    exe.write_bytes(b"exe")
    return game_dir, exe


def test_import_center_bundle_conflict_preview_and_risk_blocking(qapp, tmp_path):
    _, exe = _create_game_dir(tmp_path, "BundleGame")

    # 本地已有同名但不同 runner 的 Prefix，应生成 conflictDetails
    local_pfx_dir = config.PREFIXES_DIR / "shared-pfx"
    local_pfx_dir.mkdir(parents=True, exist_ok=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "shared-pfx": {
                    "name": "shared-pfx",
                    "path": str(local_pfx_dir),
                    "runner": "/runners/wine-9.0-amd64",
                    "type": "wine",
                    "codecs": "",
                    "winetricks": "",
                    "threetwop": False,
                }
            }
        ),
        encoding="utf-8",
    )

    bundle_file = tmp_path / "risky_bundle.json"
    bundle_file.write_text(
        json.dumps(
            {
                "game": {
                    "name": "Risky VN",
                    "path": str(exe),
                    "vndb": "v123",
                    "prefix": "shared-pfx",
                    "pre_launch_script": "/tmp/hook.sh",
                    "pre_launch_args": "gamemoderun",
                },
                "prefix": {
                    "name": "shared-pfx",
                    "type": "wine",
                    "runner": "wine-10.0-amd64",
                    "codecs": "lavfilters",
                    "winetricks": "",
                    "fonts": True,
                },
            }
        ),
        encoding="utf-8",
    )

    console = ConsoleSession()
    vm = ImportCenterViewModel(console=console)
    finished = []
    vm.importFinished.connect(finished.append)
    vm.autoFetchMetadata = False
    vm.saveLocalMeta = False

    assert vm.openBundleFile(QUrl.fromLocalFile(str(bundle_file)).toString()) is True
    assert vm.opened is True
    assert vm.activeTab == "bundle"
    assert vm.name == "Risky VN"
    assert vm.selectedPrefix == "shared-pfx"
    assert len(vm.conflictDetails) >= 2
    assert len(vm.riskWarnings) == 2
    assert vm.allowRiskyFields is False
    assert len(vm.prefixRows) > 0
    assert len(vm.gameRows) > 0

    # 未勾选 allowRiskyFields 时应拦截在表单错误提示中，不启动控制台
    vm.startSingleOrBundleImport()
    assert "High-risk" in vm.errorText
    assert console.running is False
    assert GameManager.get_game("Risky VN") is None

    # 勾选 allowRiskyFields 后放行，并复用本地已有 shared-pfx 完成入库
    vm.allowRiskyFields = True
    vm.startSingleOrBundleImport()
    assert _wait_until(lambda: len(finished) == 1 and vm.busy is False)
    assert finished == ["Risky VN"]
    assert vm.opened is False

    saved = GameManager.get_game("Risky VN")
    assert saved is not None
    assert saved.prefix == "shared-pfx"
    assert saved.pre_launch_script == "/tmp/hook.sh"


def test_import_center_builtin_template_and_manual_prefix_override(
    qapp, tmp_path, monkeypatch
):
    _, exe = _create_game_dir(tmp_path, "TemplateGame")

    console = ConsoleSession()
    vm = ImportCenterViewModel(console=console)
    vm.autoFetchMetadata = False
    vm.saveLocalMeta = False
    vm.openCenter("bundle")

    assert len(vm.builtinTemplates) > 0
    assert vm.selectBuiltinTemplate("bgi") is True
    assert vm.selectedTemplateId == "bgi"
    # bgi.json 的 prefix 在本地不存在，默认应指向 __bundle__
    assert vm.selectedPrefix == BUNDLE_PREFIX_SENTINEL

    # 手动覆写为内置虚拟 Prefix (Native)，必须跳过 Prefix 创建与 Runner 下载
    create_called = []
    monkeypatch.setattr(
        PrefixManager,
        "create_prefix",
        lambda *args, **kwargs: create_called.append(True),
    )

    vm.name = "BGI Sample"
    vm.path = str(exe)
    vm.selectedPrefix = config.NATIVE_PREFIX_NAME

    finished = []
    vm.importFinished.connect(finished.append)
    vm.startSingleOrBundleImport()
    assert _wait_until(lambda: len(finished) == 1)

    assert create_called == []
    card = GameManager.get_game("BGI Sample")
    assert card is not None
    assert card.prefix == config.NATIVE_PREFIX_NAME
    assert card.envvar.get("LANG") == "ja_JP.UTF-8"


def test_import_center_single_path_local_meta_and_drop_routing(qapp, tmp_path):
    # 准备包含 .vnmanager/meta.json 的单游戏目录
    meta_dir, meta_exe = _create_game_dir(tmp_path, "PortableGame", "portable.exe")
    LocalMetaStore.save(
        meta_dir,
        GameCard(
            name="Portable Title",
            path=str(meta_exe),
            prefix=config.NATIVE_PREFIX_NAME,
            vndb="v777",
            envvar={"WINE_TEST": "1"},
            arguments="--windowed",
        ),
    )

    # 准备包含多个子游戏的文件夹
    multi_root = tmp_path / "MultiGames"
    _create_game_dir(multi_root, "SubOne")
    _create_game_dir(multi_root, "SubTwo")

    # 准备配置包 JSON
    _, bundle_exe = _create_game_dir(tmp_path, "DropBundle")
    bundle_json = tmp_path / "drop.json"
    bundle_json.write_text(
        json.dumps(
            {
                "game": {
                    "name": "Dropped Bundle",
                    "path": str(bundle_exe),
                    "prefix": config.NATIVE_PREFIX_NAME,
                }
            }
        ),
        encoding="utf-8",
    )

    vm = ImportCenterViewModel()

    # 1. 拖入单个 .json -> bundle tab
    assert vm.handleDroppedUrls([QUrl.fromLocalFile(str(bundle_json)).toString()]) is True
    assert vm.activeTab == "bundle"
    assert vm.name == "Dropped Bundle"

    # 2. 拖入带 .vnmanager/meta.json 的单游戏目录 -> single tab 并自动回填
    assert vm.handleDroppedUrls([str(meta_dir)]) is True
    assert _wait_until(lambda: not vm.scanning)
    assert vm.activeTab == "single"
    assert vm.name == "Portable Title"
    assert vm.path == str(meta_exe)
    assert vm.vndb == "v777"
    assert vm.selectedPrefix == config.NATIVE_PREFIX_NAME

    # 3. 拖入含多个子游戏的目录 -> folder tab 填充批量列表
    assert vm.handleDroppedUrls([str(multi_root)]) is True
    assert _wait_until(lambda: not vm.scanning)
    assert vm.activeTab == "folder"
    assert vm.batchCount == 2
    assert vm.batchSelectedCount == 2

    # 4. 拖入多个独立文件路径 -> folder tab
    assert vm.handleDroppedUrls([str(meta_exe), str(bundle_exe)]) is True
    assert _wait_until(lambda: not vm.scanning)
    assert vm.activeTab == "folder"
    assert vm.batchCount == 2


def test_import_center_batch_selection_and_atomic_import(qapp, tmp_path):
    folder = tmp_path / "AdHocFolder"
    _create_game_dir(folder, "BatchOne")
    _create_game_dir(folder, "BatchTwo")

    vm = ImportCenterViewModel()
    vm.autoFetchMetadata = False
    vm.saveLocalMeta = False

    assert vm.scanAdHocFolder(str(folder)) is True
    assert vm.opened is True
    assert vm.activeTab == "folder"
    assert _wait_until(lambda: not vm.scanning)
    assert vm.batchCount == 2
    assert vm.batchSelectedCount == 2

    # 批量套用默认 Prefix，取消勾选第一项，修改第二项名称
    vm.applyBatchDefaultPrefix(config.NATIVE_PREFIX_NAME)
    assert vm.batchDefaultPrefix == config.NATIVE_PREFIX_NAME

    vm.setBatchItemSelected(0, False)
    assert vm.batchSelectedCount == 1

    model = vm.batchCandidates
    first_name = model.data(model.index(0, 0), ImportCandidateListModel.CleanNameRole)
    vm.setBatchItemName(1, "Renamed Second Game")

    finished = []
    vm.importFinished.connect(finished.append)

    vm.startBatchImport()
    assert finished == [""]
    assert vm.opened is False

    assert GameManager.get_game(first_name) is None
    imported = GameManager.get_game("Renamed Second Game")
    assert imported is not None
    assert imported.prefix == config.NATIVE_PREFIX_NAME

    report = ScanResultRepository.get_result("adhoc_batch")
    assert report is not None
    assert report.success_count == 1
    assert report.skipped_count == 1


def test_import_center_incremental_append_preserves_existing_edits_and_close_cancels(
    qapp, tmp_path, monkeypatch
):
    from core.importing.models import ImportCandidate, SourceType
    from services.importing.import_pipeline import ImportConflictKind

    vm = ImportCenterViewModel()
    model = vm.batchCandidates

    c1 = ImportCandidate(
        source_id="adhoc",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(tmp_path / "ZGame"),
        executable_path=str(tmp_path / "ZGame" / "z.exe"),
        raw_name="ZGame",
        clean_name="ZGame",
    )
    c2 = ImportCandidate(
        source_id="adhoc",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(tmp_path / "AGame"),
        executable_path=str(tmp_path / "AGame" / "a.exe"),
        raw_name="AGame",
        clean_name="AGame",
    )

    inserted = model.append_candidates([(c1, "", ImportConflictKind.NONE, "")])
    assert inserted == 1
    assert model.set_selected(0, False) is True
    assert model.set_name(0, "Custom ZGame") is True
    assert model.set_prefix(0, config.NATIVE_PREFIX_NAME) is True

    # 第二批追加不重排已有行，已有勾选/改名/Prefix 保持不变
    inserted2 = model.append_candidates([(c2, "", ImportConflictKind.NONE, "")])
    assert inserted2 == 1
    assert model.rowCount() == 2
    assert model.data(model.index(0, 0), ImportCandidateListModel.CleanNameRole) == "Custom ZGame"
    assert model.data(model.index(0, 0), ImportCandidateListModel.SelectedRole) is False
    assert model.data(model.index(0, 0), ImportCandidateListModel.PrefixNameRole) == config.NATIVE_PREFIX_NAME
    assert model.data(model.index(1, 0), ImportCandidateListModel.CleanNameRole) == "AGame"

    # 关闭导入中心应触发取消扫描
    cancel_calls = []
    monkeypatch.setattr(vm._adhoc_scan_service, "cancel", lambda: cancel_calls.append(True))
    vm._set_scanning(True)
    vm._set_opened(True)
    vm.close()
    assert cancel_calls == [True]
    assert vm.opened is False
    vm._set_scanning(False)

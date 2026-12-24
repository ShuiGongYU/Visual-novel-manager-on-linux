import json
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, QUrl
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.model.game_card import GameCard
from services.importing.import_pipeline import GameImportPipeline
from viewmodels.import_center_vm import ImportCenterViewModel
from viewmodels.shell import build_page_specs


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _make_game_dir(base_dir: Path, name: str, exe_name: str = "game.exe") -> tuple[Path, Path]:
    d = base_dir / name
    d.mkdir(parents=True, exist_ok=True)
    exe = d / exe_name
    exe.write_bytes(b"exe")
    return d, exe


def test_shell_page_specs_include_library_sources_with_existing_icon():
    specs = build_page_specs()
    sources_spec = next((s for s in specs if s.page_id == "settings.sources"), None)
    assert sources_spec is not None
    assert sources_spec.title == "Library Sources"
    assert sources_spec.section == "settings"
    assert sources_spec.qml == "pages/settings/LibrarySourcesPage.qml"
    icon_file = QML_DIR / "theme" / "icons" / f"{sources_spec.icon}.svg"
    assert icon_file.is_file()


def test_main_simplified_import_sheet_and_sidebar_progress(
    qapp, tmp_path, qml_engine, qml_create, shell_fakes, monkeypatch
):
    monkeypatch.setattr(GameImportPipeline, "trigger_auto_metadata", lambda *a, **kw: None)

    pfx_dir = config.PREFIXES_DIR / "SharedWine"
    pfx_dir.mkdir(parents=True, exist_ok=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "SharedWine": {
                    "name": "SharedWine",
                    "path": str(pfx_dir),
                    "runner": "/runners/wine",
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )

    import_center: ImportCenterViewModel = shell_fakes["import_center"]
    lib_vm = shell_fakes["library_vm"]

    batch_root = tmp_path / "BatchLib"
    _, existing_exe = _make_game_dir(batch_root, "ExistingVN")
    _make_game_dir(batch_root, "AlphaVN")
    _make_game_dir(batch_root, "BetaVN")
    GameManager.add_game(str(existing_exe), "ExistingVN", "SharedWine", "")

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        import_center.openCenter()
        sheet = main_win.findChild(QObject, "importCenterSheet")
        start_btn = main_win.findChild(QObject, "startBatchImportButton")
        combo = main_win.findChild(QObject, "batchDefaultPrefixCombo")
        hint = main_win.findChild(QObject, "containerRequiredHint")
        manual_btn = main_win.findChild(QObject, "manualAddButton")
        sidebar_progress = main_win.findChild(QObject, "sidebarImportProgress")
        assert sheet is not None
        assert start_btn is not None
        assert combo is not None
        assert hint is not None
        assert manual_btn is not None
        assert sidebar_progress is not None

        # 旧标签页、选项开关等已被删除
        assert main_win.findChild(QObject, "importModeSegmented") is None
        assert main_win.findChild(QObject, "savedSourceCombo") is None

        assert import_center.scanAdHocFolder(QUrl.fromLocalFile(str(batch_root)).toString()) is True
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert _wait_until(lambda: not import_center.scanning)
        assert import_center.batchCount == 3
        assert import_center.batchSelectedCount == 2

        # 未选容器时导入按钮禁用且显示提示
        import_center.batchDefaultPrefix = ""
        assert _wait_until(lambda: start_btn.property("enabled") is False)
        assert hint.property("visible") is True

        # 选择容器后按钮启用
        import_center.batchDefaultPrefix = "SharedWine"
        assert _wait_until(lambda: start_btn.property("enabled") is True)
        assert hint.property("visible") is False

        # 点击导入后弹窗立即关闭，侧栏显示进度/结果块
        QMetaObject.invokeMethod(start_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert _wait_until(
            lambda: import_center.importing is False and import_center.importResultVisible is True
        )
        assert sidebar_progress.property("visible") is True

        # 点击展开详情并验证游戏已入库
        import_center.toggleImportDetailsExpanded()
        details_box = main_win.findChild(QObject, "sidebarImportDetailsBox")
        assert details_box is not None
        assert _wait_until(lambda: details_box.property("visible") is True)

        lib_vm.refresh()
        assert GameManager.get_game("AlphaVN") is not None
        assert GameManager.get_game("BetaVN") is not None

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_add_library_opens_picker_before_sheet_is_created(qapp, qml_create, shell_fakes):
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    assert main_win.findChild(QObject, "importCenterSheet") is None

    shell_fakes["import_center"].openAddLibrary()

    picker = main_win.findChild(QObject, "addLibraryFolderDialog")
    assert picker is not None
    assert _wait_until(lambda: picker.property("visible") is True)
    assert main_win.findChild(QObject, "importCenterSheet").property("opened") is False
    QMetaObject.invokeMethod(picker, "close")

import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QMetaObject, QObject, QUrl
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

import viewmodels.shell as shell_mod
from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.importing.models import (
    GameSource,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
)
from core.importing.repositories import ScanResultRepository, SourceRepository
from core.model.game_card import GameCard
from viewmodels.console_vm import ConsoleSession
from viewmodels.import_center_vm import ImportCenterViewModel
from viewmodels.library_sources_vm import LibrarySourcesViewModel
from viewmodels.scan_result_vm import ScanResultViewModel
from viewmodels.shell import build_page_specs


def _wait_until(predicate, timeout_ms: int = 2500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _find_all_items(root, object_name: str = ""):
    items = []
    stack = [root]
    while stack:
        item = stack.pop()
        if not object_name or item.objectName() == object_name:
            items.append(item)
        stack.extend(item.childItems())
    return items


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


def test_console_sheet_cancel_button_stops_running_task(
    qapp, qml_engine, qml_create, shell_fakes
):
    console: ConsoleSession = shell_fakes["console"]
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 900
    height: 640
    visible: true
    Item {{
        anchors.fill: parent
        Loader {{
            anchors.fill: parent
            source: "{(QML_DIR / "dialogs" / "ConsoleSheet.qml").as_uri()}"
        }}
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        sheet = win.findChild(QObject, "consoleSheet")
        cancel_btn = win.findChild(QObject, "consoleCancelButton")
        close_btn = win.findChild(QObject, "consoleCloseButton")
        assert sheet is not None
        assert cancel_btn is not None
        assert close_btn is not None
        assert cancel_btn.property("visible") is False

        q = console.begin("Cancellable Task")
        q.add_task(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            {},
            "Long step",
        )
        console.start()
        assert _wait_until(lambda: console.running is True and sheet.property("opened") is True)
        assert cancel_btn.property("visible") is True
        assert cancel_btn.property("enabled") is True

        QMetaObject.invokeMethod(cancel_btn, "click")
        assert _wait_until(lambda: console.running is False, timeout_ms=3000)
        assert console.succeeded is False
        assert cancel_btn.property("visible") is False
        assert close_btn.property("enabled") is True
        console.close()
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_main_import_center_modes_risk_conflicts_and_scan_report(
    qapp, tmp_path, qml_engine, qml_create, shell_fakes
):
    import_center: ImportCenterViewModel = shell_fakes["import_center"]
    scan_result: ScanResultViewModel = shell_fakes["scan_result"]
    lib_vm = shell_fakes["library_vm"]

    import_center.autoFetchMetadata = False
    import_center.saveLocalMeta = False

    # 准备批量目录、单游戏本地 meta 与高风险/冲突配置包
    batch_root = tmp_path / "BatchLib"
    _make_game_dir(batch_root, "AlphaVN")
    _make_game_dir(batch_root, "BetaVN")

    meta_dir, meta_exe = _make_game_dir(tmp_path, "MetaGame", "run.exe")
    LocalMetaStore.save(
        meta_dir,
        GameCard(
            name="Meta Restored",
            path=str(meta_exe),
            prefix=config.NATIVE_PREFIX_NAME,
            vndb="v555",
        ),
    )

    local_pfx_dir = config.PREFIXES_DIR / "conflict-pfx"
    local_pfx_dir.mkdir(parents=True, exist_ok=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "conflict-pfx": {
                    "name": "conflict-pfx",
                    "path": str(local_pfx_dir),
                    "runner": "/runners/wine-9.0",
                    "type": "wine",
                    "codecs": "",
                    "winetricks": "",
                    "threetwop": False,
                }
            }
        ),
        encoding="utf-8",
    )
    _, bundle_exe = _make_game_dir(tmp_path, "BundleVN")
    bundle_json = tmp_path / "risky.json"
    bundle_json.write_text(
        json.dumps(
            {
                "game": {
                    "name": "Risky Bundle Game",
                    "path": str(bundle_exe),
                    "prefix": "conflict-pfx",
                    "pre_launch_script": "/tmp/pre.sh",
                },
                "prefix": {
                    "name": "conflict-pfx",
                    "type": "wine",
                    "runner": "wine-10.0",
                    "codecs": "lavfilters",
                    "fonts": True,
                },
            }
        ),
        encoding="utf-8",
    )

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        imp_sheet = main_win.findChild(QObject, "importCenterSheet")
        mode_seg = main_win.findChild(QObject, "importModeSegmented")
        import_btn = main_win.findChild(QObject, "importButton")
        assert imp_sheet is not None
        assert mode_seg is not None
        assert import_btn is not None

        # 1. 点击工具栏 Import 按钮打开导入中心（默认 folder 模式）
        QMetaObject.invokeMethod(import_btn, "click")
        assert _wait_until(lambda: imp_sheet.property("opened") is True)
        assert import_center.activeTab == "folder"

        # 2. 扫描临时目录并套用 Native Prefix 后批量入库
        assert import_center.scanAdHocFolder(str(batch_root)) is True
        assert _wait_until(lambda: not import_center.scanning)
        assert import_center.batchCount == 2
        import_center.applyBatchDefaultPrefix(config.NATIVE_PREFIX_NAME)
        batch_btn = imp_sheet.findChild(QObject, "startBatchImportButton")
        assert batch_btn is not None
        assert batch_btn.property("enabled") is True
        QMetaObject.invokeMethod(batch_btn, "click")
        assert _wait_until(lambda: imp_sheet.property("opened") is False)
        assert GameManager.get_game("AlphaVN") is not None
        assert GameManager.get_game("BetaVN") is not None
        assert lib_vm.totalCount == 2

        # 3. 切到 single 模式并打开带 .vnmanager/meta.json 的游戏目录
        assert import_center.openSinglePath(str(meta_dir)) is True
        assert _wait_until(lambda: imp_sheet.property("opened") is True)
        assert import_center.activeTab == "single"
        meta_badge = imp_sheet.findChild(QObject, "singleLocalMetaBadge")
        assert meta_badge is not None and meta_badge.property("visible") is True

        # 4. 通过分段控件切到 bundle 模式，验证模板加载、冲突详情与高风险提示渲染
        mode_seg.activated.emit(2)
        assert _wait_until(lambda: import_center.activeTab == "bundle")
        assert import_center.selectBuiltinTemplate("bgi") is True
        assert import_center.selectedTemplateId == "bgi"

        assert import_center.openBundleFile(QUrl.fromLocalFile(str(bundle_json)).toString()) is True
        conflict_box = imp_sheet.findChild(QObject, "bundleConflictBox")
        risk_box = imp_sheet.findChild(QObject, "bundleRiskBox")
        risk_chk = imp_sheet.findChild(QObject, "allowRiskyFieldsCheckBox")
        assert conflict_box is not None and conflict_box.property("visible") is True
        assert risk_box is not None and risk_box.property("visible") is True
        assert risk_chk is not None

        single_bundle_btn = imp_sheet.findChild(QObject, "startSingleBundleImportButton")
        QMetaObject.invokeMethod(single_bundle_btn, "click")
        assert _wait_until(lambda: "High-risk" in import_center.errorText)

        import_center.close()
        assert _wait_until(lambda: imp_sheet.property("opened") is False)

        # 5. DropArea URL 分流：直接传入 .json 触发 bundle 页打开
        drop_area = main_win.findChild(QObject, "mainDropArea")
        assert drop_area is not None
        assert import_center.handleDroppedUrls([QUrl.fromLocalFile(str(bundle_json)).toString()]) is True
        assert _wait_until(lambda: imp_sheet.property("opened") is True)
        assert import_center.activeTab == "bundle"
        import_center.close()
        assert _wait_until(lambda: imp_sheet.property("opened") is False)

        # 6. ScanResultSheet 渲染与筛选、忽略、重命名解决
        src_dir = tmp_path / "ReportSource"
        _, conflict_exe = _make_game_dir(src_dir, "AlphaVN")
        _, ignore_exe = _make_game_dir(src_dir, "ExtrasTool")
        SourceRepository.upsert_source(
            GameSource(
                id="src-ui",
                name="Report Source",
                path=str(src_dir),
                default_prefix=config.NATIVE_PREFIX_NAME,
                save_local_meta=False,
            )
        )
        ScanResultRepository.save_result(
            ScanResult(
                source_id="src-ui",
                source_name="Report Source",
                scan_time="2026-12-18 04:00:00",
                items=[
                    ScanResultItem(
                        path=str(conflict_exe),
                        status=ScanItemStatus.REQUIRES_CONFIRMATION,
                        game_name="AlphaVN",
                        related_game_name="AlphaVN",
                        message="Name conflict",
                    ),
                    ScanResultItem(
                        path=str(ignore_exe),
                        status=ScanItemStatus.FAILED,
                        game_name="ExtrasTool",
                        message="Not a game",
                    ),
                ],
            )
        )

        report_sheet = main_win.findChild(QObject, "scanResultSheet")
        filter_seg = main_win.findChild(QObject, "scanResultFilterSegmented")
        assert report_sheet is not None and filter_seg is not None
        assert scan_result.openForSource("src-ui") is True
        assert _wait_until(lambda: report_sheet.property("opened") is True)

        filter_seg.activated.emit(1)
        assert _wait_until(lambda: scan_result.filterStatus == ScanItemStatus.REQUIRES_CONFIRMATION)
        assert scan_result.items.rowCount() == 1

        assert scan_result.resolveConflictWithNewName(str(conflict_exe), "AlphaVN (Alt)") is True
        assert GameManager.get_game("AlphaVN (Alt)") is not None

        filter_seg.activated.emit(0)
        assert _wait_until(lambda: scan_result.filterStatus == "all")
        assert scan_result.ignorePath(str(ignore_exe)) is True

        close_report_btn = report_sheet.findChild(QObject, "closeScanResultButton")
        QMetaObject.invokeMethod(close_report_btn, "click")
        assert _wait_until(lambda: report_sheet.property("opened") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_settings_library_sources_page_crud_and_edit_sheet(
    qapp, tmp_path, qml_engine, qml_create, shell_fakes
):
    settings_nav = shell_fakes["settings_nav"]
    sources_vm: LibrarySourcesViewModel = shell_fakes["library_sources"]

    mounted_dir = tmp_path / "MountedDrive"
    mounted_dir.mkdir()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        settings_win = qml_create(QML_DIR / "SettingsWindow.qml")
        assert QTest.qWaitForWindowExposed(settings_win)
        settings_win.requestActivate()
        assert QTest.qWaitForWindowActive(settings_win)

        settings_nav.activate("settings.sources")
        assert _wait_until(
            lambda: settings_win.findChild(QObject, "librarySourcesSettingsPage") is not None
        )
        page = settings_win.findChild(QObject, "librarySourcesSettingsPage")
        assert page is not None

        assert sources_vm.addSource(
            str(mounted_dir),
            "External Drive",
            config.NATIVE_PREFIX_NAME,
            True,
            True,
            True,
            True,
        )
        assert _wait_until(lambda: len(_find_all_items(page, "sourceMountBadge")) == 1)
        badges = _find_all_items(page, "sourceMountBadge")
        assert badges[0].property("text") == "Mounted"

        edit_btns = _find_all_items(page, "editSourceButton")
        assert len(edit_btns) == 1
        QMetaObject.invokeMethod(edit_btns[0], "click")

        edit_sheet = settings_win.findChild(QObject, "editSourceSheet")
        assert edit_sheet is not None
        assert _wait_until(lambda: edit_sheet.property("opened") is True)

        name_field = settings_win.findChild(QObject, "editSourceNameField")
        save_btn = settings_win.findChild(QObject, "saveSourceEditButton")
        assert name_field is not None and save_btn is not None
        name_field.setProperty("text", "Updated Drive")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: edit_sheet.property("opened") is False)
        assert SourceRepository.list_sources()[0].name == "Updated Drive"
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_shell_create_main_window_wires_import_singletons_and_startup_scan(
    qapp, tmp_path, monkeypatch
):
    # 构造一个启用启动扫描且无游戏（空结果）的常驻源，验证启动后自动扫描但不弹出报告
    empty_src_dir = tmp_path / "EmptyStartup"
    empty_src_dir.mkdir()
    SourceRepository.upsert_source(
        GameSource(
            id="src-startup-empty",
            name="Empty Startup",
            path=str(empty_src_dir),
            default_prefix=config.NATIVE_PREFIX_NAME,
            auto_scan_on_start=True,
        )
    )

    captured = {}

    class _DummyEngine:
        def setParent(self, _parent):
            pass

        def load(self, _url):
            pass

        def rootObjects(self):
            return [captured["win"]]

    dummy_win = QQuickWindow()
    captured["win"] = dummy_win

    def _fake_create_qml_engine(app, settings=None, singletons=None):
        captured["singletons"] = dict(singletons or {})
        return _DummyEngine(), None

    monkeypatch.setattr(shell_mod, "create_qml_engine", _fake_create_qml_engine)

    win = shell_mod.create_main_window(qapp)
    try:
        assert win is dummy_win
        singletons = captured["singletons"]
        assert "GameImport" not in singletons
        assert isinstance(singletons["ImportCenter"], ImportCenterViewModel)
        assert isinstance(singletons["LibrarySources"], LibrarySourcesViewModel)
        assert isinstance(singletons["ScanResult"], ScanResultViewModel)

        import_center: ImportCenterViewModel = singletons["ImportCenter"]
        library_sources: LibrarySourcesViewModel = singletons["LibrarySources"]
        scan_result: ScanResultViewModel = singletons["ScanResult"]
        lib_vm = singletons["LibraryViewModel"]

        # QTimer.singleShot(0, scanStartupSources) 执行完成后生成报告但不打扰用户弹窗
        assert _wait_until(
            lambda: ScanResultRepository.get_result("src-startup-empty") is not None
            and library_sources.scanning is False
        )
        assert scan_result.opened is False

        # importFinished 携带非空游戏名时刷新并选中该游戏
        _, exe = _make_game_dir(tmp_path, "ImportedSelect")
        GameManager.add_game(str(exe), "ImportedSelect", config.NATIVE_PREFIX_NAME, "")
        import_center.importFinished.emit("ImportedSelect")
        assert lib_vm.selectedName == "ImportedSelect"

        # 手动快速增量扫描结束后自动打开报告面板
        library_sources.scanSource("src-startup-empty", True)
        assert _wait_until(lambda: scan_result.opened is True)
        assert scan_result.sourceId == "src-startup-empty"
    finally:
        dummy_win.close()
        dummy_win.deleteLater()

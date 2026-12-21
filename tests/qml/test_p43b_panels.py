import json
import sys
import time
from types import SimpleNamespace

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from core.timetracker.system_utils import SystemUtils as TrackerSystemUtils
from services.game_process_manager import GameProcessManager
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_logs_vm import GameLogs
from viewmodels.import_center_vm import ImportCenterViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_inspector_subpage_push_back_and_drawer_widening_no_warnings(
    qapp, qml_engine, qml_create, shell_fakes, qml_theme_controller
):
    qml_theme_controller.set_reduce_motion(True)
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    shell_fakes["library_vm"].refresh()
    editor: GameEditorViewModel = shell_fakes["game_editor"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 1100
    height: 760
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        editor.load("CLANNAD")
        drawer = win.findChild(QObject, "inspectorDrawer")
        assert drawer is not None
        assert _wait_until(lambda: drawer.property("opened") is True)
        assert drawer.property("drawerWidth") == 380

        # 推入高级设置面板、修改游戏参数并在返回时触发 flush
        adv_row = win.findChild(QObject, "advancedSettingsRow")
        assert adv_row is not None
        QMetaObject.invokeMethod(adv_row, "clicked")
        assert _wait_until(lambda: editor.subpage == "advanced")

        args_field = win.findChild(QObject, "advArgumentsField")
        assert args_field is not None
        args_field.setProperty("text", "-subpage-arg")
        QMetaObject.invokeMethod(args_field, "textEdited")
        QMetaObject.invokeMethod(args_field, "editingFinished")

        back_adv = win.findChild(QObject, "advancedBackButton")
        QMetaObject.invokeMethod(back_adv, "click")
        assert _wait_until(lambda: editor.subpage == "")
        assert GameManager.get_game("CLANNAD").arguments == "-subpage-arg"

        # 推入图片管理面板：drawerWidth 变 640 且宽度弹簧展开，返回后恢复 380
        img_row = win.findChild(QObject, "manageImagesRow")
        QMetaObject.invokeMethod(img_row, "clicked")
        assert _wait_until(lambda: editor.subpage == "images")
        assert drawer.property("drawerWidth") == 640
        assert _wait_until(lambda: drawer.property("width") >= 635)

        back_img = win.findChild(QObject, "imagesBackButton")
        QMetaObject.invokeMethod(back_img, "click")
        assert _wait_until(lambda: editor.subpage == "")
        assert drawer.property("drawerWidth") == 380
        assert _wait_until(lambda: drawer.property("width") <= 385)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_console_sheet_locked_while_running_and_closable_after_finish(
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
        id: host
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
        close_btn = win.findChild(QObject, "consoleCloseButton")
        assert sheet is not None and close_btn is not None

        q = console.begin("Running Task")
        q.add_task(
            [sys.executable, "-c", "import time; print('step'); time.sleep(0.15)"],
            {},
            "Wait step",
        )
        console.start()
        assert _wait_until(lambda: console.running is True and sheet.property("opened") is True)

        # 运行中：按钮禁用、Esc 不可关、调 close() 也保持拦截状态
        assert close_btn.property("enabled") is False
        assert sheet.property("closable") is False
        QTest.keyClick(win, Qt.Key.Key_Escape)
        console.close()
        assert sheet.property("opened") is True

        # 完成后按钮可用，点击关闭
        assert _wait_until(lambda: console.running is False, timeout_ms=3000)
        assert console.succeeded is True
        assert close_btn.property("enabled") is True
        QMetaObject.invokeMethod(close_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_import_env_var_and_manual_tracking_sheets_smoke(
    qapp, tmp_path, qml_engine, qml_create, shell_fakes, monkeypatch
):
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [{"id": "lang", "name": "Japanese", "key": "LANG", "value": "ja_JP.UTF-8"}],
    )
    SettingsManager().set(config.USER_CONF_GLOBAL_VARIABLES, {"lang": True})

    import_json = tmp_path / "export.json"
    import_json.write_text(
        json.dumps(
            {
                "game": {"name": "Imported Title", "path": "/games/imp.exe", "vndb": "v99"},
                "prefix": {"name": "wine-a", "type": "wine", "runner": "wine-10"},
            }
        ),
        encoding="utf-8",
    )

    GameManager.add_game("/games/track.exe", "TrackGame", config.NATIVE_PREFIX_NAME, "")
    editor: GameEditorViewModel = shell_fakes["game_editor"]
    env_vm: EnvVarManagerModel = shell_fakes["env_var_manager"]
    import_vm: ImportCenterViewModel = shell_fakes["import_center"]

    # 替身 tracker 与窗口列表
    pm = GameProcessManager.get_instance()
    fake_tracker = SimpleNamespace(tracker=SimpleNamespace(desktop_utils=object()))
    monkeypatch.setattr(pm, "get_tracker", lambda _name: fake_tracker)
    monkeypatch.setattr(
        TrackerSystemUtils,
        "get_window_list",
        staticmethod(lambda _utils, wine_only: [("Wine Window", 101)] if wine_only else [("Native Window", 100)]),
    )
    attached = []
    monkeypatch.setattr(pm, "start_manual_tracking", lambda n, w, t: attached.append((n, w, t)))

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 1000
    height: 700
    visible: true

    Loader {{
        anchors.fill: parent
        source: "{(QML_DIR / "dialogs" / "EnvVarManagerSheet.qml").as_uri()}"
    }}
    Loader {{
        anchors.fill: parent
        source: "{(QML_DIR / "dialogs" / "ImportCenterSheet.qml").as_uri()}"
    }}
    Loader {{
        id: trackLoader
        anchors.fill: parent
        source: "{(QML_DIR / "dialogs" / "ManualTrackingSheet.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        # EnvVarManagerSheet 冒烟
        env_sheet = win.findChild(QObject, "envVarManagerSheet")
        add_btn = win.findChild(QObject, "addEnvVarButton")
        save_btn = win.findChild(QObject, "saveEnvVarButton")
        env_vm.open()
        assert _wait_until(lambda: env_sheet.property("opened") is True)
        QMetaObject.invokeMethod(add_btn, "click")
        assert len(env_vm.rows) == 2
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: env_sheet.property("opened") is False)
        assert len(SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, [])) == 2

        # ImportCenterSheet 冒烟
        imp_sheet = win.findChild(QObject, "importCenterSheet")
        cancel_imp = win.findChild(QObject, "cancelImportCenterButton")
        assert import_vm.addBundleFile(import_json.as_uri()) is True
        assert _wait_until(lambda: imp_sheet.property("opened") is True)
        QMetaObject.invokeMethod(cancel_imp, "click")
        assert _wait_until(lambda: imp_sheet.property("opened") is False)

        # ManualTrackingSheet 冒烟
        editor.load("TrackGame")
        track_sheet = win.findChild(QObject, "manualTrackingSheet")
        attach_btn = win.findChild(QObject, "attachTrackingButton")
        editor.openManualTracking()
        QMetaObject.invokeMethod(track_sheet, "open")
        assert _wait_until(lambda: track_sheet.property("opened") is True)
        assert editor.trackingWindows == ["Native Window"]
        QMetaObject.invokeMethod(attach_btn, "click")
        assert _wait_until(lambda: track_sheet.property("opened") is False)
        assert attached == [("TrackGame", 100, "Native Window")]
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_log_window_smoke_reuse_and_unwatch_on_close(
    qapp, qml_engine, qml_create, shell_fakes
):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    lib_vm = shell_fakes["library_vm"]
    pm = GameProcessManager.get_instance()
    pm.runners_logs["CLANNAD"] = "first line"

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        # 通过 Main.qml 打开主窗口内日志子路由页，重复触发保持同一页面
        lib_vm.openLogs("CLANNAD")
        assert _wait_until(lambda: main_win.property("_subRoute") == "logs")
        assert main_win.property("_logGameName") == "CLANNAD"
        title_text = main_win.findChild(QObject, "pageTitleText")
        assert title_text is not None
        assert title_text.property("text") == "Execution Logs: CLANNAD"

        log_area = main_win.findChild(QObject, "logTextArea")
        assert _wait_until(lambda: log_area is not None and log_area.property("text") == "first line")
        lib_vm.openLogs("CLANNAD")
        assert main_win.property("_subRoute") == "logs"
        assert main_win.property("_logGameName") == "CLANNAD"

        # 返回后退出日志页并触发 unwatch
        back_btn = main_win.findChild(QObject, "subRouteBackButton")
        assert back_btn is not None
        QMetaObject.invokeMethod(back_btn, "click")
        assert _wait_until(lambda: main_win.property("_subRoute") == "")
        assert _wait_until(lambda: "CLANNAD" not in logs_vm._watches)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)

import argparse
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# 必须在导入 core / app 之前隔离 HOME，防止触碰真实用户配置目录
_TEMP_HOME = tempfile.mkdtemp(prefix="lvnm_shell_shot_")
os.environ["HOME"] = _TEMP_HOME
atexit.register(shutil.rmtree, _TEMP_HOME, ignore_errors=True)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_LVNM_DIR = _REPO_ROOT / "lvnm"
if str(_LVNM_DIR) not in sys.path:
    sys.path.insert(0, str(_LVNM_DIR))

from PySide6.QtCore import QEventLoop, QMetaObject, QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app import QML_DIR, create_qml_engine
from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.library_vm import LibraryViewModel
from viewmodels.navigation import NavigationModel, PageSpec


class _MockBridge(QObject):
    legacyGamesChanged = Signal()

    @Slot(str)
    def open(self, page_id: str) -> None:
        pass

    @Slot()
    def close_all(self) -> None:
        pass


class _MockWindowController(QObject):
    forceCloseChanged = Signal()
    criticalThreadsFinished = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._force_close = False
        self.simulate_critical = False

    def get_force_close(self) -> bool:
        return self._force_close

    def set_force_close(self, value: bool) -> None:
        val = bool(value)
        if val != self._force_close:
            self._force_close = val
            self.forceCloseChanged.emit()

    forceClose = Property(bool, get_force_close, set_force_close, notify=forceCloseChanged)

    @Slot(result="QVariantMap")
    def restoreGeometry(self):
        return {"width": 1200, "height": 800, "maximized": False}

    @Slot(int, int, bool)
    def saveGeometry(self, width: int, height: int, maximized: bool) -> None:
        pass

    @Slot(result=bool)
    def hasRunningCritical(self) -> bool:
        return self.simulate_critical

    @Slot()
    def waitForCritical(self) -> None:
        self.criticalThreadsFinished.emit()


class _DummyRunner:
    def is_running(self) -> bool:
        return True


def _wait_ms(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _fake_specs() -> list[PageSpec]:
    return [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec("prefixes", "Prefixes", "layers", "manage"),
        PageSpec("runners", "Runners", "cpu", "manage"),
        PageSpec("statistics", "Statistics", "chart-column", "manage"),
        PageSpec("settings.general", "General", "settings", "settings"),
        PageSpec("settings.timetracker", "Timetracker", "clock", "settings"),
        PageSpec("settings.savedata", "Savedata", "cloud", "settings"),
        PageSpec("settings.emulation", "Emulation", "gamepad", "settings"),
        PageSpec("settings.system_info", "System Info", "monitor", "settings"),
        PageSpec("settings.about", "About", "info", "settings"),
    ]


def _make_cover_png(target: Path, top_hex: str, bottom_hex: str) -> None:
    img = QImage(240, 360, QImage.Format.Format_ARGB32)
    painter = QPainter(img)
    grad = QLinearGradient(0, 0, 240, 360)
    grad.setColorAt(0.0, QColor(top_hex))
    grad.setColorAt(1.0, QColor(bottom_hex))
    painter.fillRect(img.rect(), grad)
    painter.end()
    img.save(str(target), "PNG")


def _seed_fake_library_data() -> None:
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "proton-ge": {"name": "proton-ge", "type": "proton", "path": "/tmp/p1", "runner": "/tmp/r1"},
                "wine-vn": {"name": "wine-vn", "type": "wine", "path": "/tmp/p2", "runner": "/tmp/r2"},
            }
        ),
        encoding="utf-8",
    )
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Playing", "Completed"])
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})

    cover_sp = config.COVERS_DIR / "summer_pockets.png"
    cover_cl = config.COVERS_DIR / "clannad.png"
    cover_wa = config.COVERS_DIR / "wa2.png"
    _make_cover_png(cover_sp, "#1B9CFC", "#3B3B98")
    _make_cover_png(cover_cl, "#F8EFBA", "#F97F51")
    _make_cover_png(cover_wa, "#D6A2E8", "#6D214F")

    games = [
        ("Summer Pockets", "proton-ge", "Playing", str(cover_sp), "2026-12-16 20:15:00", "14:25:00"),
        ("ATRI -My Dear Moments-", "proton-ge", "Playing", "", "2026-12-10 19:00:00", "03:40:00"),
        ("CLANNAD", "wine-vn", "Completed", str(cover_cl), "2026-11-12 22:00:00", "42:10:00"),
        ("White Album 2", "wine-vn", "", str(cover_wa), "2026-10-01 21:00:00", "28:05:00"),
    ]
    exe_dir = Path(_TEMP_HOME) / "games"
    exe_dir.mkdir(parents=True, exist_ok=True)
    log_mgr = LogManager()

    for idx, (name, prefix, label, cover, last_played, duration) in enumerate(games):
        exe_path = exe_dir / f"game_{idx}.exe"
        exe_path.write_bytes(b"MZ" + bytes([idx]) * 16)
        GameManager.add_game(str(exe_path), name, prefix, f"v{idx + 1}")
        GameManager.update_game(
            name,
            {"label": label, "cover_path": cover, "last_played": last_played},
        )
        card = GameManager.get_game(name)
        log_name = log_mgr.get_log_name_from_path(card)
        log_mgr.get_app_file(log_name).write_text(
            "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n"
            f"2026-12-01 10:00:00;2026-12-01 12:00:00;{duration};{duration};game_{idx}.exe;{name};ok;\n",
            encoding="utf-8",
        )

    pm = GameProcessManager.get_instance()
    pm.monitor_timer.stop()
    pm.active_runners["Summer Pockets"] = _DummyRunner()


def _capture_settings_only(out_dir: Path, accent: str) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(sys.argv[:1])
    bridge = _MockBridge()
    specs = _fake_specs()
    engine, theme_ctrl = create_qml_engine(
        app,
        persist_theme=False,
        singletons={
            "NavigationModel": NavigationModel(specs, section_filter={"library", "manage"}, bridge=bridge),
            "SettingsNavigationModel": NavigationModel(specs, section_filter={"settings"}, bridge=bridge),
            "LibraryViewModel": LibraryViewModel(bridge=bridge),
            "GameEditor": GameEditorViewModel(bridge=bridge),
            "WindowController": _MockWindowController(),
            "LegacyBridge": bridge,
        },
    )
    theme_ctrl.set_mode("dark")
    theme_ctrl.set_accent(accent)
    theme_ctrl.set_reduce_motion(True)

    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_DIR / "SettingsWindow.qml")))
    settings_win = comp.create()
    if not isinstance(settings_win, QQuickWindow):
        return 1
    settings_win.show()
    QTest.qWaitForWindowExposed(settings_win)
    _wait_ms(180)
    settings_win.grabWindow().save(str(out_dir / "dark-settings.png"))
    settings_win.close()
    return 0


def _capture(
    main_win: QQuickWindow,
    theme_ctrl,
    lib_vm: LibraryViewModel,
    game_editor: GameEditorViewModel,
    win_ctrl: _MockWindowController,
    out_dir: Path,
    accent: str,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)
    theme_ctrl.set_accent(accent)

    # 1. 游戏库页浅色与深色截图
    QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    QTest.qWaitForWindowActive(main_win)
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(180)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main.png"))

    # 2. 检查器编辑态（深/浅色）
    lib_vm.set_selected_name("Summer Pockets")
    game_editor.load("Summer Pockets")
    inspector = main_win.findChild(QObject, "inspectorDrawer")
    if inspector is not None:
        QMetaObject.invokeMethod(inspector, "open")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            _wait_ms(220)
            main_win.grabWindow().save(str(out_dir / f"{mode}-inspector-edit.png"))
        theme_ctrl.set_mode("dark")
        _wait_ms(120)
        main_win.grabWindow().save(str(out_dir / "dark-inspector.png"))

        # 3. 名称自动补全下拉截图
        name_field = inspector.findChild(QObject, "inspectorNameField")
        if name_field is not None:
            thumb_file = Path(_TEMP_HOME) / "auto_thumb.png"
            _make_cover_png(thumb_file, "#54A0FF", "#2E86DE")
            QMetaObject.invokeMethod(name_field.property("inputField"), "forceActiveFocus")
            _wait_ms(80)
            game_editor.nameSuggestions._set_results(
                [
                    {
                        "title": "Summer Pockets",
                        "id": "v20424",
                        "thumbUrl": thumb_file.as_uri(),
                        "data": {"id": "v20424", "title": "Summer Pockets"},
                    },
                    {
                        "title": "Summer Pockets REFLECTION BLUE",
                        "id": "v27437",
                        "thumbUrl": thumb_file.as_uri(),
                        "data": {"id": "v27437", "title": "Summer Pockets REFLECTION BLUE"},
                    },
                ]
            )
            _wait_ms(180)
            main_win.grabWindow().save(str(out_dir / "dark-autocomplete.png"))
            game_editor.nameSuggestions.clear()
            _wait_ms(80)

        # 4. 存档源配置面板截图
        savedata_sheet = inspector.findChild(QObject, "savedataConfigSheet")
        if savedata_sheet is not None:
            savedata_sheet.openWithConfig(
                {
                    "version": 1,
                    "mode": "folders",
                    "folders": [
                        {
                            "path": "/home/user/Games/SummerPockets/savedata",
                            "excluded": ["config.dat", "cache/tmp.bin"],
                            "source_id": "primary",
                        }
                    ],
                    "file_groups": [],
                },
                "/home/user/Games/SummerPockets",
            )
            _wait_ms(220)
            main_win.grabWindow().save(str(out_dir / "dark-savedata-config.png"))
            QMetaObject.invokeMethod(savedata_sheet, "close")
            _wait_ms(120)

        QMetaObject.invokeMethod(inspector, "close")
        _wait_ms(140)

    # 5. 检查器新建态（深/浅色）
    game_editor.startCreate()
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(220)
        main_win.grabWindow().save(str(out_dir / f"{mode}-inspector-create.png"))
    theme_ctrl.set_mode("dark")
    game_editor.close()
    _wait_ms(140)

    # 6. 右键菜单打开状态
    sections_view = main_win.findChild(QObject, "sectionsListView")
    lib_page = sections_view.parent() if sections_view is not None else None
    if lib_page is not None and sections_view is not None:
        lib_page.openGameContextMenu("Summer Pockets", sections_view, 180, 180)
        _wait_ms(180)
        main_win.grabWindow().save(str(out_dir / "dark-context-menu.png"))
        ctx_menu = main_win.findChild(QObject, "gameContextMenu")
        if ctx_menu is not None:
            QMetaObject.invokeMethod(ctx_menu, "close")
            _wait_ms(100)

    # 7. 删除确认对话框
    del_item = main_win.findChild(QObject, "menuDeleteItem")
    del_dlg = main_win.findChild(QObject, "deleteConfirmDialog")
    if lib_page is not None and sections_view is not None and del_item is not None and del_dlg is not None:
        lib_page.openGameContextMenu("CLANNAD", sections_view, 180, 180)
        _wait_ms(80)
        QMetaObject.invokeMethod(del_item, "click")
        _wait_ms(200)
        main_win.grabWindow().save(str(out_dir / "dark-delete-dialog.png"))
        QMetaObject.invokeMethod(del_dlg, "close")
        _wait_ms(100)

    # 8. 退出确认对话框截图
    win_ctrl.simulate_critical = True
    main_win.requestActivate()
    main_win.close()
    _wait_ms(220)
    main_win.grabWindow().save(str(out_dir / "dark-exit-dialog.png"))
    win_ctrl.set_force_close(True)

    # 离屏 OpenGL RHI 下同进程第二个 QQuickWindow 纹理会失效，用子进程单独截取设置窗口
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--only",
            "settings",
            "--accent",
            accent,
            "--screenshot",
            str(out_dir),
        ],
        check=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LVNM P4.2 QML 外壳与游戏库离屏截图工具")
    parser.add_argument(
        "--theme",
        choices=config.THEME_MODES,
        default="dark",
        help="初始主题模式",
    )
    parser.add_argument(
        "--accent",
        choices=tuple(config.THEME_ACCENTS.keys()),
        default=config.DEFAULT_THEME_ACCENT,
        help="强调色",
    )
    parser.add_argument(
        "--screenshot",
        type=Path,
        default=None,
        metavar="DIR",
        help="输出深/浅色库页、检查器、右键菜单、删除与退出对话框截图到指定目录后退出",
    )
    parser.add_argument(
        "--only",
        choices=("all", "settings"),
        default="all",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)

    if args.only == "settings":
        if args.screenshot is None:
            return 1
        return _capture_settings_only(args.screenshot, args.accent)

    app = QGuiApplication(sys.argv[:1])
    _seed_fake_library_data()

    bridge = _MockBridge()
    specs = _fake_specs()
    main_nav = NavigationModel(specs, section_filter={"library", "manage"}, bridge=bridge)
    settings_nav = NavigationModel(specs, section_filter={"settings"}, bridge=bridge)
    library_vm = LibraryViewModel(bridge=bridge)
    game_editor = GameEditorViewModel(bridge=bridge)
    win_ctrl = _MockWindowController()

    game_editor.saved.connect(library_vm.onGameSaved)
    game_editor.deleted.connect(library_vm.onGameDeleted)

    engine, theme_ctrl = create_qml_engine(
        app,
        persist_theme=False,
        singletons={
            "NavigationModel": main_nav,
            "SettingsNavigationModel": settings_nav,
            "LibraryViewModel": library_vm,
            "GameEditor": game_editor,
            "WindowController": win_ctrl,
            "LegacyBridge": bridge,
        },
    )
    theme_ctrl.set_mode(args.theme)
    theme_ctrl.set_accent(args.accent)

    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    roots = engine.rootObjects()
    if not roots or not isinstance(roots[0], QQuickWindow):
        return 1

    main_win = roots[0]
    main_win.show()

    if args.screenshot is not None:
        _capture(main_win, theme_ctrl, library_vm, game_editor, win_ctrl, args.screenshot, args.accent)
        main_win.close()
        return 0

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

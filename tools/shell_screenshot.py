import argparse
import atexit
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

from PySide6.QtCore import QEventLoop, QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app import QML_DIR, create_qml_engine
from core import config
from viewmodels.navigation import NavigationModel, PageSpec


class _MockBridge(QObject):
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


def _wait_ms(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _fake_specs() -> list[PageSpec]:
    return [
        PageSpec("library", "All Games", "gamepad-2", "library"),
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


def _capture(main_win: QQuickWindow, theme_ctrl, win_ctrl: _MockWindowController, out_dir: Path, accent: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    theme_ctrl.set_reduce_motion(True)
    theme_ctrl.set_accent(accent)

    # 主窗口浅色与深色截图
    QTest.qWaitForWindowExposed(main_win)
    for mode in ("light", "dark"):
        theme_ctrl.set_mode(mode)
        _wait_ms(160)
        main_win.grabWindow().save(str(out_dir / f"{mode}-main.png"))

    # 退出确认对话框截图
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
    parser = argparse.ArgumentParser(description="LVNM P4.1 QML 新外壳离屏截图工具")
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
        help="输出主窗口深/浅色、设置窗口与退出确认对话框截图到指定目录后退出",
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
    bridge = _MockBridge()
    specs = _fake_specs()
    main_nav = NavigationModel(specs, section_filter={"library", "manage"}, bridge=bridge)
    settings_nav = NavigationModel(specs, section_filter={"settings"}, bridge=bridge)
    win_ctrl = _MockWindowController()

    engine, theme_ctrl = create_qml_engine(
        app,
        persist_theme=False,
        singletons={
            "NavigationModel": main_nav,
            "SettingsNavigationModel": settings_nav,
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
        _capture(main_win, theme_ctrl, win_ctrl, args.screenshot, args.accent)
        main_win.close()
        return 0

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

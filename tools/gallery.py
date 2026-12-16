import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_LVNM_DIR = _REPO_ROOT / "lvnm"
if str(_LVNM_DIR) not in sys.path:
    sys.path.insert(0, str(_LVNM_DIR))

from PySide6.QtCore import QEventLoop, QMetaObject, QTimer, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow

from app import create_qml_engine
from core import config

SECTIONS = (
    "tokens",
    "icons",
    "buttons",
    "inputs",
    "controls",
    "feedback",
    "containers",
    "navigation",
    "motion",
)


def _collect_icon_names() -> list[str]:
    icons_dir = _LVNM_DIR / "qml" / "theme" / "icons"
    if not icons_dir.is_dir():
        return []
    return sorted(p.stem for p in icons_dir.glob("*.svg"))


def _wait_ms(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _capture_screenshots(window: QQuickWindow, theme_ctrl, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    prev_reduce = theme_ctrl.reduceMotion
    theme_ctrl.set_reduce_motion(True)
    _wait_ms(120)

    try:
        # 1. 每个分区 × light/dark（强调色 blue）
        theme_ctrl.set_accent("blue")
        for mode in ("light", "dark"):
            theme_ctrl.set_mode(mode)
            for idx, section in enumerate(SECTIONS):
                window.setProperty("currentSection", idx)
                _wait_ms(150)
                window.grabWindow().save(str(out_dir / f"{mode}-{section}.png"))

        # 2. 按钮分区 × 5 种强调色（dark）
        buttons_idx = SECTIONS.index("buttons")
        theme_ctrl.set_mode("dark")
        window.setProperty("currentSection", buttons_idx)
        for accent in config.THEME_ACCENTS.keys():
            theme_ctrl.set_accent(accent)
            _wait_ms(100)
            window.grabWindow().save(str(out_dir / f"dark-buttons-{accent}.png"))

        # 3. 抽屉与对话框打开状态（dark + blue）
        theme_ctrl.set_accent("blue")
        window.setProperty("currentSection", SECTIONS.index("containers"))
        _wait_ms(100)

        QMetaObject.invokeMethod(window, "openDrawer", Qt.ConnectionType.DirectConnection)
        _wait_ms(120)
        window.grabWindow().save(str(out_dir / "dark-drawer.png"))
        QMetaObject.invokeMethod(window, "closeOverlays", Qt.ConnectionType.DirectConnection)
        _wait_ms(80)

        QMetaObject.invokeMethod(window, "openDialog", Qt.ConnectionType.DirectConnection)
        _wait_ms(120)
        window.grabWindow().save(str(out_dir / "dark-dialog.png"))
        QMetaObject.invokeMethod(window, "closeOverlays", Qt.ConnectionType.DirectConnection)
        _wait_ms(80)
    finally:
        theme_ctrl.set_reduce_motion(prev_reduce)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LVNM P3 设计系统画廊")
    parser.add_argument(
        "--theme",
        choices=config.THEME_MODES,
        default=config.DEFAULT_THEME_MODE,
        help="主题模式",
    )
    parser.add_argument(
        "--accent",
        choices=tuple(config.THEME_ACCENTS.keys()),
        default=config.DEFAULT_THEME_ACCENT,
        help="强调色",
    )
    parser.add_argument(
        "--reduce-motion",
        action="store_true",
        help="开启减少动效",
    )
    parser.add_argument(
        "--screenshot",
        type=Path,
        default=None,
        metavar="DIR",
        help="生成各分区、强调色与弹层截图到指定目录后退出",
    )
    args = parser.parse_args(argv)

    app = QGuiApplication(sys.argv[:1])
    engine, theme_ctrl = create_qml_engine(app, persist_theme=False)
    theme_ctrl.set_mode(args.theme)
    theme_ctrl.set_accent(args.accent)
    theme_ctrl.set_reduce_motion(args.reduce_motion)

    engine.rootContext().setContextProperty("galleryIconNames", _collect_icon_names())
    gallery_qml = _REPO_ROOT / "tools" / "gallery" / "Gallery.qml"
    engine.load(QUrl.fromLocalFile(str(gallery_qml)))

    roots = engine.rootObjects()
    if not roots:
        return 1

    window = roots[0]
    if not isinstance(window, QQuickWindow):
        return 1

    if args.screenshot is not None:
        window.show()
        _capture_screenshots(window, theme_ctrl, args.screenshot)
        window.close()
        return 0

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

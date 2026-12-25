import sys
import os
import signal
import logging
import setproctitle
import ssl
import certifi
import shiboken6
from core.logging_manager import setup_logging, shutdown_logging
from pathlib import Path
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtCore import Qt, QTimer
from PySide6.QtQml import QQmlApplicationEngine
from core import config
from core.memory import configure_allocator
from viewmodels.language_manager import LanguageManager
from viewmodels.shell import create_main_window
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService
from services.game_process_manager import GameProcessManager
from services.settings_service import SettingsService
from services.managed_thread import ManagedThread
from services.qt_logging import install_qt_message_handler, uninstall_qt_message_handler
from services.timetracker.utils_factory import get_desktop_utils
from core.launchers.launcher_base_game import LauncherBaseGame
from cli_handler import CliHandler
from core.settings_manager import SettingsManager

def install_translator(app, settings):
    language = settings.get(config.USER_CONF_LANGUAGE, "")
    manager = LanguageManager.get_instance(app)
    manager.apply(language)
    return manager

def apply_ui_scale_env(settings) -> bool:
    """在创建 QApplication 之前写入 QT_SCALE_FACTOR，环境里已有时不覆盖；返回是否由本函数写入。"""
    if "QT_SCALE_FACTOR" in os.environ:
        return False
    factor = SettingsService.ui_scale_factor(settings)
    if factor == 1.0:
        return False
    os.environ["QT_SCALE_FACTOR"] = str(factor)
    return True

def _load_app_icon() -> QIcon:
    """按打包 hicolor 图标优先、开发环境回退主题图标的顺序加载应用图标。"""
    app_id = config.APP_ID
    sizes = ("512x512", "256x256", "128x128", "64x64", "48x48", "32x32")
    prefixes: list[Path] = []
    appdir = os.environ.get("APPDIR")
    if appdir:
        prefixes.append(Path(appdir) / "usr")
    if SystemUtils.get_runtime_type() == "flatpak":
        prefixes.append(Path("/app"))
    prefixes.extend([Path("/usr"), Path("/usr/local")])

    icon = QIcon()
    for prefix in prefixes:
        for size in sizes:
            candidate = prefix / "share" / "icons" / "hicolor" / size / "apps" / f"{app_id}.png"
            if candidate.is_file():
                icon.addFile(str(candidate))
        if not icon.isNull():
            return icon

    fallback = config.BASE_DIR / "qml" / "theme" / "app_icon.png"
    if fallback.is_file():
        icon.addFile(str(fallback))
        return icon

    return QIcon.fromTheme(app_id)


def destroy_qml_engines(app) -> None:
    """须在 app 析构前调用：app 析构后 Qt 不再派发事件，图片加载线程收不到退出通知，进程会卡死。"""
    for engine in app.findChildren(
        QQmlApplicationEngine, options=Qt.FindChildOption.FindDirectChildrenOnly
    ):
        shiboken6.delete(engine)


def main():
    configure_allocator()
    setproctitle.setproctitle("vn-manager")
    settings = SettingsManager()

    if SystemUtils.get_runtime_type() == "appimage":
        # Force system CA bundle instead of PyInstaller's bundled one
        cert_path = certifi.where()
        os.environ['SSL_CERT_FILE'] = cert_path
        os.environ['REQUESTS_CA_BUNDLE'] = cert_path
    
    # QtQuick.Dialogs 原生桌面文件对话框集成
    os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"
    # Qt 6.11 QML 增量回收会偶发段错误，改为一次性回收
    os.environ.setdefault("QV4_GC_TIMELIMIT", "0")
    # 图片上传显存后不留内存副本；仅限单窗口，多窗口共用图片会显示空白
    os.environ.setdefault("QSG_TRANSIENT_IMAGES", "1")
    os.environ.setdefault("QSG_ATLAS_WIDTH", "512")
    os.environ.setdefault("QSG_ATLAS_HEIGHT", "512")

    # Close with ctrl c in terminal
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    # 先解析参数，--help 与 --version 直接退出时不产生日志文件
    args = CliHandler().parse()

    # Log
    log_level = settings.get("log_level", "info")
    setup_logging(log_level)
    install_qt_message_handler()

    # Scale with system scale
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    scale_env_set = apply_ui_scale_env(settings)
    app = QGuiApplication(sys.argv)
    app.setDesktopFileName(config.APP_ID)
    app.setWindowIcon(_load_app_icon())
    # 缩放只在 QGuiApplication 构造时读取，读完即移除，避免被游戏和模拟器子进程继承
    if scale_env_set:
        os.environ.pop("QT_SCALE_FACTOR", None)
    DesktopService.register_resolution_probes()
    LauncherBaseGame.desktop_utils_provider = staticmethod(get_desktop_utils)

    install_translator(app, settings)

    logger = logging.getLogger(__name__)
    logger.debug(sys.argv)

    remaining_threads = []

    def _on_about_to_quit():
        # 先停止计时器以便本次游玩时长落盘，再统一中断并等待后台线程
        process_mgr = GameProcessManager.get_instance()
        for name in list(process_mgr.active_trackers.keys()):
            process_mgr.stop_tracking(name)
        remaining_threads[:] = ManagedThread.shutdown_all(3000)

    app.aboutToQuit.connect(_on_about_to_quit)

    # Launch UI
    if len(sys.argv) == 1:
        SystemUtils.init_software_config()
        window = create_main_window(app, settings)
        window.show()
        QTimer.singleShot(0, SystemUtils.print_diagnostic_report)
    else:
        from cli_controller import CliController
        controller = CliController()
        controller.handle_args(args)
    
    exit_code = app.exec()
    if remaining_threads:
        names = ", ".join(type(t).__name__ for t in remaining_threads)
        logger.warning("退出时仍有后台线程未结束，将强制终止进程: %s", names)
        uninstall_qt_message_handler()
        shutdown_logging()
        os._exit(exit_code)

    destroy_qml_engines(app)
    uninstall_qt_message_handler()
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
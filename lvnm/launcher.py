import sys
import os
import signal
import logging
import setproctitle
import ssl
import certifi
from core.logging_manager import setup_logging
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QTimer, QTranslator, QLocale
from core import config
from viewmodels.shell import create_main_window
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService
from services.game_process_manager import GameProcessManager
from services.settings_service import SettingsService
from services.managed_thread import ManagedThread
from services.timetracker.utils_factory import get_desktop_utils
from core.launchers.launcher_base_game import LauncherBaseGame
from cli_handler import CliHandler
from core.settings_manager import SettingsManager

def install_translator(app, settings):
    language = settings.get(config.USER_CONF_LANGUAGE, "")
    supported_codes = {lang["code"] for lang in config.LANGUAGES}
    if language not in supported_codes:
        language = ""
    locale = QLocale(language) if language else QLocale.system()

    translator = QTranslator(app)
    loaded = translator.load(locale, "lvnm", "_", str(config.LOCALE_DIR))
    if loaded:
        app.installTranslator(translator)
        return translator
    return None

def apply_ui_scale_env(settings) -> bool:
    """在创建 QApplication 之前写入 QT_SCALE_FACTOR，环境里已有时不覆盖；返回是否由本函数写入。"""
    if "QT_SCALE_FACTOR" in os.environ:
        return False
    factor = SettingsService.ui_scale_factor(settings)
    if factor == 1.0:
        return False
    os.environ["QT_SCALE_FACTOR"] = str(factor)
    return True

def main():
    setproctitle.setproctitle("linux-vn-manager-lvnm")
    settings = SettingsManager()

    if SystemUtils.get_runtime_type() == "appimage":
        # Force system CA bundle instead of PyInstaller's bundled one
        cert_path = certifi.where()
        os.environ['SSL_CERT_FILE'] = cert_path
        os.environ['REQUESTS_CA_BUNDLE'] = cert_path
    
    # QFileDialog native system integration
    os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"

    # Close with ctrl c in terminal
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    # Log
    log_level = settings.get("log_level", "info")
    setup_logging(log_level)

    # Cli
    cli = CliHandler()
    args = cli.parse()

    # Scale with system scale (?)
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    
    scale_env_set = apply_ui_scale_env(settings)
    app = QApplication(sys.argv)
    # 缩放只在 QApplication 构造时读取，读完即移除，避免被游戏和模拟器子进程继承
    if scale_env_set:
        os.environ.pop("QT_SCALE_FACTOR", None)
    DesktopService.register_resolution_probes()
    LauncherBaseGame.desktop_utils_provider = staticmethod(get_desktop_utils)

    translator = install_translator(app, settings)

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
        logging.shutdown()
        os._exit(exit_code)

    logging.shutdown()
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
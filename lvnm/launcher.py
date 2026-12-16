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
from ui.main_window import MainWindow
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService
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
    
    app = QApplication(sys.argv)
    DesktopService.register_resolution_probes()
    from core.launchers.launcher_base_game import LauncherBaseGame
    from services.timetracker.utils_factory import get_desktop_utils
    LauncherBaseGame.desktop_utils_provider = staticmethod(get_desktop_utils)

    translator = install_translator(app, settings)

    # Load UI size
    zoom = settings.get("ui_zoom", 1.0) # Default to 1.0
    DesktopService.apply_ui_zoom(zoom)

    logger = logging.getLogger(__name__)
    logger.debug(sys.argv)

    # Launch UI
    if len(sys.argv) == 1:
        SystemUtils.init_software_config()
        window = MainWindow()
        window.show()
        QTimer.singleShot(0, SystemUtils.print_diagnostic_report)
    else:
        from cli_controller import CliController
        controller = CliController()
        controller.handle_args(args)
    
    exit_code = app.exec()
    logging.shutdown()
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
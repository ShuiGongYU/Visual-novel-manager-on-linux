import logging
import os
import re
import subprocess

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from core.system_utils import SystemUtils

logger = logging.getLogger(__name__)


class DesktopService:
    """封装依赖 Qt 桌面/窗口系统的功能（打开链接、文件浏览、缩放与屏幕信息）。"""

    @staticmethod
    def register_resolution_probes():
        SystemUtils.flatpak_edid_resolution_probe = DesktopService.get_mainscreen_resolution_flatpak_edid
        SystemUtils.qt_resolution_probe = DesktopService.get_mainscreen_resolution_qt

    @staticmethod
    def apply_ui_zoom(zoom_factor: float):
        """
        Applies a global font-based zoom to the entire application.
        1.0 = Normal, 1.2 = 20% larger, etc.
        """
        app = QApplication.instance()
        if not app:
            return

        font = app.font()
        base_size = 10
        font.setPointSizeF(base_size * zoom_factor)
        app.setFont(font)

    @staticmethod
    def browse_files(path: str):
        if not path:
            logger.error(f"Path does not exist: {path}")
            raise ValueError(f"Path does not exist: {path}")

        if os.path.isdir(path):
            folder_path = os.path.abspath(path)
        else:
            folder_path = os.path.dirname(os.path.abspath(path))

        if os.path.exists(folder_path):
            runtime = SystemUtils.get_runtime_type()
            if runtime == "appimage":
                clean_env = SystemUtils.get_clean_env()
                clean_env.pop("LD_LIBRARY_PATH", None)
                logger.debug("browse_files using xdg-open")
                subprocess.Popen(["xdg-open", folder_path], env=clean_env)
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(folder_path))
        else:
            logger.error(f"Path does not exist: {folder_path}")
            raise ValueError(f"Path does not exist: {folder_path}")

    @staticmethod
    def open_url(url: str):
        """Open external URLs"""
        runtime = SystemUtils.get_runtime_type()
        if runtime == "appimage":
            clean_env = SystemUtils.get_clean_env()
            clean_env.pop("LD_LIBRARY_PATH", None)
            logger.debug(f"open_url using xdg-open for: {url}")
            try:
                subprocess.Popen(["xdg-open", url], env=clean_env)
            except Exception as e:
                logger.error(f"Failed to execute xdg-open: {e}")
        else:
            QDesktopServices.openUrl(QUrl(url))

    @staticmethod
    def get_mainscreen_resolution_qt() -> tuple[int, int] | None:
        """Estimate screen pixels from Qt when the compositor mode is unavailable."""
        app = QApplication.instance()
        screen = app.primaryScreen() if app else None
        if not screen:
            return None

        size = screen.size()
        scale = screen.devicePixelRatio()
        if size.width() <= 0 or size.height() <= 0 or scale <= 0:
            return None

        resolution = round(size.width() * scale), round(size.height() * scale)
        logger.debug(f"Qt screen estimate: {size.width()}x{size.height()} at {scale}x -> {resolution[0]}x{resolution[1]}")
        return resolution

    @staticmethod
    def get_mainscreen_resolution_flatpak_edid() -> tuple[int, int] | None:
        """Read the primary output's EDID on the host when Flatpak hides sysfs."""
        app = QApplication.instance()
        screen = app.primaryScreen() if app else None
        output_name = screen.name() if screen else ""
        if not output_name or not re.fullmatch(r"[A-Za-z0-9_.-]+", output_name):
            return None

        script = 'for file in /sys/class/drm/card*-"$1"/edid; do if [ -r "$file" ]; then cat "$file"; exit 0; fi; done; exit 1'
        try:
            result = subprocess.run(["flatpak-spawn", "--host", "sh", "-c", script, "sh", output_name], capture_output=True, timeout=5, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            logger.debug(f"Host EDID lookup unavailable for {output_name}: {error}")
            return None

        resolution = SystemUtils._parse_edid_resolution(result.stdout)
        if resolution:
            logger.debug(f"Host EDID for {output_name}: {resolution[0]}x{resolution[1]}")
        return resolution

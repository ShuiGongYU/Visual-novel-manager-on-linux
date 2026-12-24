"""游戏窗口截图服务：按环境选择 Hyprland grim、X11/XWayland 或 xdg-desktop-portal。"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import unquote, urlparse

from PySide6.QtCore import SLOT, QBuffer, QCoreApplication, QEventLoop, QFile, QIODevice, QObject, QTimer, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
from PySide6.QtGui import QGuiApplication

from core.game_manager import GameManager
from core.screenshot_storage import (
    is_allowed_screenshot_file,
    is_valid_png,
    resolve_save_dir,
    save_png_atomic,
)
from core.system_utils import SystemUtils as MainSystemUtils
from core.timetracker.system_utils import SystemUtils as TimeTrackSystemUtils
from core.timetracker.x11_utils import X11Utils
from services.game_process_manager import GameProcessManager
from services.timetracker.utils_factory import get_desktop_utils

logger = logging.getLogger(__name__)

CAPTURE_TIMEOUT_SECONDS = 15.0
PORTAL_TIMEOUT_SECONDS = 60.0
_PORTAL_SERVICE = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_PORTAL_SCREENSHOT_IFACE = "org.freedesktop.portal.Screenshot"
_PORTAL_REQUEST_IFACE = "org.freedesktop.portal.Request"


@dataclass(frozen=True)
class CaptureResult:
    ok: bool
    path: str = ""
    location: str = ""
    error: str = ""
    notice: str = ""
    backend: str = ""


def _build_host_command(command: list[str]) -> tuple[list[str], dict[str, str] | None]:
    runtime = MainSystemUtils.get_runtime_type()
    if runtime == "flatpak":
        return ["flatpak-spawn", "--host", *command], None
    if runtime == "appimage":
        env = MainSystemUtils.get_clean_env()
        env.pop("LD_LIBRARY_PATH", None)
        return list(command), env
    return list(command), None


def _find_host_tool(tool: str, *, runner: Callable[..., Any] = subprocess.run) -> str | None:
    if MainSystemUtils.get_runtime_type() == "flatpak":
        try:
            proc = runner(
                ["flatpak-spawn", "--host", "which", tool],
                capture_output=True,
                text=True,
                timeout=3,
            )
            found = (proc.stdout or "").strip().splitlines()
            return found[0] if proc.returncode == 0 and found else None
        except (OSError, subprocess.SubprocessError):
            return None
    return shutil.which(tool)


def _run_capture_cmd(
    command: list[str],
    *,
    timeout: float = CAPTURE_TIMEOUT_SECONDS,
    runner: Callable[..., Any] = subprocess.run,
) -> tuple[bytes | None, str]:
    full_cmd, env = _build_host_command(command)
    try:
        proc = runner(
            full_cmd,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return None, QCoreApplication.translate("ScreenshotService", "Screenshot command timed out after %1s.").replace("%1", str(int(timeout)))
    except FileNotFoundError:
        return None, QCoreApplication.translate("ScreenshotService", "Screenshot tool '%1' is not installed.").replace("%1", command[0])
    except OSError as exc:
        return None, QCoreApplication.translate("ScreenshotService", "Failed to run screenshot tool '%1': %2").replace("%1", command[0]).replace("%2", str(exc))

    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        detail = stderr or f"exit code {proc.returncode}"
        return None, QCoreApplication.translate("ScreenshotService", "Screenshot tool '%1' failed: %2").replace("%1", command[0]).replace("%2", detail)

    data = proc.stdout or b""
    if not is_valid_png(data):
        return None, QCoreApplication.translate("ScreenshotService", "Screenshot tool '%1' returned invalid PNG data.").replace("%1", command[0])
    return data, ""


class ScreenshotService:
    """负责定位运行中游戏窗口、执行截图、原子落盘及安全移至回收站。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ScreenshotService", text)

    def __init__(
        self,
        *,
        process_manager: Optional[GameProcessManager] = None,
        desktop_utils_factory: Callable[[], Any] = get_desktop_utils,
        x11_utils_factory: Callable[[], Any] = X11Utils,
        subprocess_runner: Callable[..., Any] = subprocess.run,
        tool_finder: Optional[Callable[[str], str | None]] = None,
        is_hyprland_fn: Optional[Callable[[], bool]] = None,
        portal_capturer: Optional[Callable[[], tuple[bytes | None, str]]] = None,
        qt_window_capturer: Optional[Callable[[int], tuple[bytes | None, str]]] = None,
        base_dir: Optional[Path] = None,
    ) -> None:
        self._process_mgr = process_manager
        self._desktop_utils_factory = desktop_utils_factory
        self._x11_utils_factory = x11_utils_factory
        self._runner = subprocess_runner
        self._tool_finder = tool_finder or (lambda tool: _find_host_tool(tool, runner=self._runner))
        self._is_hyprland = is_hyprland_fn or (lambda: MainSystemUtils.is_desktop_environment("HYPRLAND"))
        self._portal_capturer = portal_capturer or self._capture_via_portal
        self._qt_window_capturer = qt_window_capturer or self._capture_via_qt_x11
        self._base_dir = base_dir

    def _pm(self) -> GameProcessManager:
        return self._process_mgr or GameProcessManager.get_instance()

    def _resolve_game_window(
        self, game_name: str, game_card, utils_factory: Callable[[], Any], *, use_tracker: bool = True
    ) -> tuple[Any, Any, str]:
        """定位运行中游戏对应的 (desktop_utils, wid, error)。"""
        pm = self._pm()
        runner = pm.active_runners.get(game_name)
        tracker = pm.active_trackers.get(game_name)

        desktop_utils = None
        if use_tracker and tracker is not None:
            tracker_service = getattr(tracker, "tracker", None)
            desktop_utils = getattr(tracker_service, "desktop_utils", None)
            worker = getattr(tracker_service, "worker", None)
            worker_wid = getattr(worker, "window_id", None) if worker is not None else None
            if desktop_utils is not None and worker_wid:
                return desktop_utils, worker_wid, ""

        if desktop_utils is None:
            try:
                desktop_utils = utils_factory()
            except Exception as exc:
                logger.warning("初始化桌面窗口工具失败: %s", exc)
                return None, None, self._tr("Could not connect to the desktop window manager: %1").replace("%1", str(exc))

        if desktop_utils is None:
            return None, None, self._tr("Desktop window utilities are unavailable.")

        prefix_info = getattr(runner, "prefix_info", None) if runner is not None else None
        is_emulated = bool(isinstance(prefix_info, dict) and str(prefix_info.get("type", "")).startswith("emulation-"))
        if is_emulated and prefix_info.get("path"):
            process_path = str(prefix_info["path"])
            cmdline_hint = getattr(runner, "cmdline_hint", None)
        else:
            process_path = str(getattr(game_card, "path", "") or "")
            cmdline_hint = None

        process_name = os.path.basename(process_path)
        if not process_name:
            return desktop_utils, None, self._tr("Game executable path is unavailable.")

        pids = TimeTrackSystemUtils.get_pids_by_name(process_name, cmdline_hint=cmdline_hint)
        if not pids:
            return desktop_utils, None, self._tr("Could not find the running process for '%1'.").replace("%1", game_name)

        wid, _title = desktop_utils.find_window_by_pid(pids, process_path)
        if not wid:
            return desktop_utils, None, self._tr("Could not find the game window for '%1'.").replace("%1", game_name)
        return desktop_utils, wid, ""

    def _capture_hyprland(self, game_name: str, game_card) -> tuple[bytes | None, str]:
        """Hyprland 下严格使用 grim -T <stableId> 截取目标窗口，失败绝不回退全屏。"""
        if not self._tool_finder("grim"):
            return None, self._tr("grim is not installed. Install grim to capture game windows on Hyprland.")

        stable_id = ""
        # 计时器记录的窗口可能已被游戏重建，查不到时重新按进程定位
        for use_tracker in (True, False):
            desktop_utils, wid, err = self._resolve_game_window(
                game_name, game_card, self._desktop_utils_factory, use_tracker=use_tracker
            )
            if err or not wid:
                return None, err or self._tr("Could not find the Hyprland game window.")
            if not hasattr(desktop_utils, "get_window_stable_id"):
                return None, self._tr("Hyprland window IPC is unavailable; refusing to capture the full screen.")
            stable_id = str(desktop_utils.get_window_stable_id(wid) or "").strip()
            if stable_id:
                break
        if not stable_id:
            return None, self._tr("Hyprland did not report a stableId for the game window.")

        return _run_capture_cmd(["grim", "-T", stable_id, "-"], runner=self._runner)

    def _capture_x11_window(self, wid: Any) -> tuple[bytes | None, str, str]:
        wid_str = str(wid)
        if self._tool_finder("maim"):
            data, err = _run_capture_cmd(["maim", "-i", wid_str, "-f", "png"], runner=self._runner)
            if data is not None:
                return data, "", "maim"
            return None, err, "maim"

        if self._tool_finder("import"):
            data, err = _run_capture_cmd(["import", "-window", wid_str, "png:-"], runner=self._runner)
            if data is not None:
                return data, "", "import"
            return None, err, "import"

        try:
            wid_int = int(wid, 0) if isinstance(wid, str) else int(wid)
        except (TypeError, ValueError):
            return None, self._tr("No supported X11 screenshot tool (maim or import) is installed."), ""

        data, err = self._qt_window_capturer(wid_int)
        return data, err, "qt-x11"

    @staticmethod
    def _capture_via_qt_x11(wid: int) -> tuple[bytes | None, str]:
        app = QGuiApplication.instance()
        if app is None or QGuiApplication.platformName() != "xcb":
            return None, ScreenshotService._tr("No supported X11 screenshot tool (maim or import) is installed.")
        screen = app.primaryScreen()
        if screen is None:
            return None, ScreenshotService._tr("No active screen is available for window capture.")
        pixmap = screen.grabWindow(wid)
        if pixmap.isNull():
            return None, ScreenshotService._tr("Qt failed to capture the X11 game window.")
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        saved = pixmap.save(buf, "PNG")
        data = bytes(buf.data())
        buf.close()
        if not saved or not is_valid_png(data):
            return None, ScreenshotService._tr("Failed to encode the captured window as PNG.")
        return data, ""

    @staticmethod
    def _capture_via_portal() -> tuple[bytes | None, str]:
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return None, ScreenshotService._tr("Could not connect to the D-Bus session bus for screenshot portal.")

        iface = QDBusInterface(_PORTAL_SERVICE, _PORTAL_PATH, _PORTAL_SCREENSHOT_IFACE, bus)
        if not iface.isValid():
            return None, ScreenshotService._tr("xdg-desktop-portal Screenshot interface is unavailable.")

        token = f"vnmanager_{uuid.uuid4().hex}"
        sender = bus.baseService().removeprefix(":").replace(".", "_")
        request_path = f"{_PORTAL_PATH}/request/{sender}/{token}"
        loop = QEventLoop()
        result_holder: dict[str, Any] = {"done": False, "code": -1, "uri": ""}

        class _PortalListener(QObject):
            @Slot("uint", "QVariantMap")
            def handle(self, code: int, results: dict[str, Any]) -> None:
                result_holder["done"] = True
                result_holder["code"] = int(code)
                result_holder["uri"] = str((results or {}).get("uri") or "")
                loop.quit()

        listener = _PortalListener()
        subscription = (
            _PORTAL_SERVICE,
            request_path,
            _PORTAL_REQUEST_IFACE,
            "Response",
            listener,
            SLOT("handle(uint,QVariantMap)"),
        )
        # 先订阅再请求，响应可能早于方法返回
        if not bus.connect(*subscription):
            return None, ScreenshotService._tr("Could not subscribe to screenshot portal response.")

        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(int(PORTAL_TIMEOUT_SECONDS * 1000))
        try:
            reply = iface.call("Screenshot", "", {"handle_token": token, "interactive": False})
            if reply.type() == QDBusMessage.MessageType.ErrorMessage:
                detail = reply.errorMessage() or reply.errorName() or "D-Bus error"
                return None, ScreenshotService._tr("Screenshot portal request failed: %1").replace("%1", detail)
            loop.exec()
        finally:
            timer.stop()
            bus.disconnect(*subscription)

        if not result_holder["done"]:
            return None, ScreenshotService._tr("Screenshot portal timed out.")
        if result_holder["code"] != 0:
            return None, ScreenshotService._tr("Screenshot portal request was cancelled or denied.")

        parsed = urlparse(result_holder["uri"])
        if parsed.scheme != "file" or not parsed.path:
            return None, ScreenshotService._tr("Screenshot portal returned an unsupported URI.")
        file_path = Path(unquote(parsed.path))
        try:
            data = file_path.read_bytes()
        except OSError as exc:
            return None, ScreenshotService._tr("Failed to read portal screenshot file: %1").replace("%1", str(exc))
        if not is_valid_png(data):
            return None, ScreenshotService._tr("Screenshot portal returned invalid PNG data.")
        return data, ""

    def capture(self, game_name: str, preferred_location: str = "app") -> CaptureResult:
        if not game_name:
            return CaptureResult(ok=False, error=self._tr("No game is selected."))
        if not self._pm().is_game_running(game_name):
            return CaptureResult(ok=False, error=self._tr("Start the game before taking a screenshot."))

        game_card = GameManager.get_game(game_name)
        if game_card is None:
            return CaptureResult(ok=False, error=self._tr("Game '%1' was not found.").replace("%1", game_name))

        target_dir, actual_location, used_fallback = resolve_save_dir(
            game_name,
            game_card.path,
            preferred_location,
            base_dir=self._base_dir,
        )
        notices: list[str] = []
        if used_fallback:
            notices.append(
                self._tr("The game folder is not writable; screenshot was saved to the app data folder.")
            )

        data: bytes | None = None
        err = ""
        backend = ""

        if self._is_hyprland():
            backend = "hyprland-grim"
            data, err = self._capture_hyprland(game_name, game_card)
        else:
            # KDE/GNOME 的计时器窗口号不是 X11 窗口号，须重新查 X11/XWayland 窗口
            _utils, wid, resolve_err = self._resolve_game_window(
                game_name, game_card, self._x11_utils_factory, use_tracker=False
            )
            if wid:
                data, err, backend = self._capture_x11_window(wid)
            else:
                if resolve_err:
                    logger.debug("未找到 X11 游戏窗口，改用 portal: %s", resolve_err)
                backend = "portal"
                data, err = self._portal_capturer()
                if data is not None:
                    notices.append(
                        self._tr("Captured via system screenshot portal; the image may include the entire screen.")
                    )

        if data is None:
            return CaptureResult(
                ok=False,
                error=err or self._tr("Failed to capture screenshot."),
                backend=backend,
            )

        try:
            saved_path = save_png_atomic(data, target_dir)
        except (OSError, ValueError) as exc:
            return CaptureResult(
                ok=False,
                error=self._tr("Failed to save screenshot: %1").replace("%1", str(exc)),
                backend=backend,
            )

        return CaptureResult(
            ok=True,
            path=str(saved_path),
            location=actual_location,
            notice=" ".join(notices),
            backend=backend,
        )

    @staticmethod
    def move_to_trash(
        raw_path: str,
        game_name: str,
        game_path: str,
        *,
        base_dir: Optional[Path] = None,
    ) -> bool:
        """校验路径归属后将截图移到系统回收站。"""
        if not is_allowed_screenshot_file(raw_path, game_name, game_path, base_dir=base_dir):
            logger.warning("拒绝删除非本游戏截图目录内的路径: %r (game=%r)", raw_path, game_name)
            return False
        ok = QFile.moveToTrash(str(Path(raw_path).resolve()))
        if not ok:
            logger.warning("移到回收站失败: %r", raw_path)
        return bool(ok)

import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile
from core.system_utils import SystemUtils
from services.workers.system_info_workers import SystemInfoWorker
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_PENDING = "…"


class SystemInfoModel(QObject):
    """系统信息页：按平台特性生成只读行，进入页面时后台采集一次并回填。"""

    rowsChanged = Signal()
    loadingChanged = Signal()

    def __init__(
        self,
        *,
        platform: PlatformProfile = CURRENT_PLATFORM,
        worker_factory: Callable[[], Any] = SystemInfoWorker,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform
        self._worker_factory = worker_factory
        self._worker: Optional[Any] = None
        self._loading = False
        self._last_results: Optional[tuple[dict, dict]] = None
        self._rows: list[dict[str, Any]] = self._build_rows()
        LanguageManager.get_instance().languageChanged.connect(self._retranslate)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SystemInfoModel", text)

    def _build_rows(self) -> list[dict[str, Any]]:
        runtime = SystemUtils.get_runtime_type()
        suffix = {"appimage": "AppImage", "flatpak": "Flatpak"}.get(runtime, "native")
        definitions: list[tuple[str, str, Optional[Feature]]] = [
            ("app_version", self._tr("VN Manager Version"), None),
            ("os", self._tr("OS"), None),
            ("kernel", self._tr("Kernel"), None),
            ("desktop", self._tr("Desktop"), None),
            ("cpu", self._tr("CPU"), None),
            ("gpu", self._tr("GPU"), None),
            ("vulkan_support", self._tr("Vulkan Support"), Feature.WINE_CONFIGURATION),
            ("gamescope", self._tr("Gamescope"), Feature.GAMESCOPE),
            ("upscale", self._tr("linux-rt-upscaler"), Feature.RT_UPSCALER),
            ("umu_run", self._tr("Umu-run"), Feature.WINE_CONFIGURATION),
            ("winetricks", self._tr("Winetricks"), Feature.WINE_CONFIGURATION),
        ]
        definitions.extend(
            (f"gstreamer:{pkg}", pkg, Feature.WINE_CONFIGURATION) for pkg in SystemUtils.GSTREAMER_PACKAGES
        )
        rows: list[dict[str, Any]] = []
        for key, label, feature in definitions:
            if feature is not None and not self._platform.supports(feature):
                continue
            value = f"{config.VERSION}  ({suffix})" if key == "app_version" else _PENDING
            rows.append({"key": key, "label": label, "value": value, "state": "neutral"})
        return rows

    def get_rows(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._rows]

    rows = Property("QVariantList", get_rows, notify=rowsChanged)

    def get_loading(self) -> bool:
        return self._loading

    loading = Property(bool, get_loading, notify=loadingChanged)

    def _set_loading(self, loading: bool) -> None:
        if loading != self._loading:
            self._loading = loading
            self.loadingChanged.emit()

    @Slot()
    def refresh(self) -> None:
        if self._worker is not None:
            return
        worker = self._worker_factory()
        worker.results_ready.connect(self._on_results)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        self._set_loading(True)
        worker.start()

    def _on_worker_finished(self) -> None:
        self._worker = None
        self._set_loading(False)

    @staticmethod
    def _installed(installed: Any, version: Any = None) -> tuple[str, str]:
        if not installed:
            return SystemInfoModel._tr("Not installed"), "missing"
        text = SystemInfoModel._tr("Installed")
        return (f"{text}  (v{version})" if version else text), "ok"

    def _retranslate(self) -> None:
        self._rows = self._build_rows()
        if self._last_results is not None:
            self._on_results(*self._last_results)
        else:
            self.rowsChanged.emit()

    def _apply(self, values: dict[str, tuple[str, str]]) -> None:
        for row in self._rows:
            if row["key"] in values:
                row["value"], row["state"] = values[row["key"]]
        self.rowsChanged.emit()

    def _on_results(self, system_info: dict, software_info: dict) -> None:
        self._last_results = (dict(system_info), dict(software_info))
        if not system_info and not software_info:
            self._apply({row["key"]: ("?", "neutral") for row in self._rows if row["key"] != "app_version"})
            return

        values: dict[str, tuple[str, str]] = {
            "os": (str(system_info.get("os", "?")), "neutral"),
            "kernel": (str(system_info.get("kernel", "?")), "neutral"),
            "desktop": (
                f'{system_info.get("desktop_environment", "?")} - {system_info.get("session_type", "?")}',
                "neutral",
            ),
            "cpu": (str(system_info.get("cpu", "?")), "neutral"),
            "gpu": (str(system_info.get("gpu", "?")), "neutral"),
        }
        vulkan = software_info.get("vulkan_support")
        values["vulkan_support"] = (self._tr("Supported"), "ok") if vulkan else (self._tr("Not supported"), "missing")
        for key in ("gamescope", "upscale", "umu_run", "winetricks"):
            values[key] = self._installed(software_info.get(key), software_info.get(f"{key}_version"))
        gstreamer = software_info.get("gstreamer_packages", {})
        for pkg in SystemUtils.GSTREAMER_PACKAGES:
            values[f"gstreamer:{pkg}"] = self._installed(gstreamer.get(pkg))
        self._apply(values)

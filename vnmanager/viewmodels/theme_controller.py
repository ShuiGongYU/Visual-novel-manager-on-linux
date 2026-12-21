import logging
from typing import Optional

from PySide6.QtCore import Property, QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication

from core import config
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)


class ThemeController(QObject):
    """主题、强调色与辅助功能偏好控制器，向 QML 暴露响应式属性。"""

    modeChanged = Signal()
    darkChanged = Signal()
    accentChanged = Signal()
    accentColorChanged = Signal()
    reduceMotionChanged = Signal()
    reduceTransparencyChanged = Signal()
    liquidOpticsChanged = Signal()
    performanceModeChanged = Signal()
    secondaryBackdropModeChanged = Signal()

    def __init__(
        self,
        settings: Optional[SettingsManager] = None,
        persist: bool = True,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._persist = persist
        self._settings = settings if settings is not None else (SettingsManager() if persist else None)

        self._mode: str = config.DEFAULT_THEME_MODE
        self._accent: str = config.DEFAULT_THEME_ACCENT
        self._reduce_motion: bool = config.DEFAULT_REDUCE_MOTION
        self._reduce_transparency: bool = config.DEFAULT_REDUCE_TRANSPARENCY
        self._liquid_optics: bool = config.DEFAULT_LIQUID_OPTICS
        self._performance_mode: bool = config.DEFAULT_PERFORMANCE_MODE
        self._secondary_backdrop_mode: str = config.DEFAULT_SECONDARY_BACKDROP_MODE
        self._system_dark: bool = False

        self._load_initial()
        self._bind_system_color_scheme()

    def _load_initial(self) -> None:
        if self._settings is None:
            return

        raw_mode = self._settings.get(config.USER_CONF_THEME_MODE, config.DEFAULT_THEME_MODE)
        self._mode = self._validate_mode(raw_mode)

        raw_accent = self._settings.get(config.USER_CONF_ACCENT, config.DEFAULT_THEME_ACCENT)
        self._accent = self._validate_accent(raw_accent)

        raw_reduce = self._settings.get(config.USER_CONF_REDUCE_MOTION, config.DEFAULT_REDUCE_MOTION)
        self._reduce_motion = self._validate_bool(
            raw_reduce, "减少动效", config.DEFAULT_REDUCE_MOTION
        )

        raw_transparency = self._settings.get(
            config.USER_CONF_REDUCE_TRANSPARENCY, config.DEFAULT_REDUCE_TRANSPARENCY
        )
        self._reduce_transparency = self._validate_bool(
            raw_transparency, "减少透明度", config.DEFAULT_REDUCE_TRANSPARENCY
        )

        raw_optics = self._settings.get(
            config.USER_CONF_LIQUID_OPTICS, config.DEFAULT_LIQUID_OPTICS
        )
        self._liquid_optics = self._validate_bool(
            raw_optics, "实时光学交互", config.DEFAULT_LIQUID_OPTICS
        )

        raw_performance = self._settings.get(
            config.USER_CONF_PERFORMANCE_MODE, config.DEFAULT_PERFORMANCE_MODE
        )
        self._performance_mode = self._validate_bool(
            raw_performance, "性能模式", config.DEFAULT_PERFORMANCE_MODE
        )

        raw_backdrop = self._settings.get(
            config.USER_CONF_SECONDARY_BACKDROP_MODE,
            config.DEFAULT_SECONDARY_BACKDROP_MODE,
        )
        self._secondary_backdrop_mode = self._validate_secondary_backdrop_mode(raw_backdrop)

    def _bind_system_color_scheme(self) -> None:
        app = QGuiApplication.instance()
        if not isinstance(app, QGuiApplication):
            return
        hints = app.styleHints()
        if hints is None:
            return
        self._system_dark = hints.colorScheme() == Qt.ColorScheme.Dark
        hints.colorSchemeChanged.connect(self._on_system_color_scheme_changed)

    @Slot(Qt.ColorScheme)
    def _on_system_color_scheme_changed(self, scheme: Qt.ColorScheme) -> None:
        is_dark = scheme == Qt.ColorScheme.Dark
        if is_dark == self._system_dark:
            return
        old_dark = self.dark
        self._system_dark = is_dark
        if self.dark != old_dark:
            self.darkChanged.emit()
            self.accentColorChanged.emit()

    @staticmethod
    def _validate_mode(value: object) -> str:
        if isinstance(value, str) and value in config.THEME_MODES:
            return value
        logger.warning("无效的主题模式 %r，回退到默认值 %s", value, config.DEFAULT_THEME_MODE)
        return config.DEFAULT_THEME_MODE

    @staticmethod
    def _validate_accent(value: object) -> str:
        if isinstance(value, str) and value in config.THEME_ACCENTS:
            return value
        logger.warning("无效的强调色 %r，回退到默认值 %s", value, config.DEFAULT_THEME_ACCENT)
        return config.DEFAULT_THEME_ACCENT

    @staticmethod
    def _validate_bool(value: object, label: str, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        logger.warning("无效的%s配置 %r，回退到默认值 %s", label, value, default)
        return default

    def _save_setting(self, key: str, value: object) -> None:
        if self._persist and self._settings is not None:
            self._settings.set(key, value)

    def get_mode(self) -> str:
        return self._mode

    def set_mode(self, value: str) -> None:
        validated = self._validate_mode(value)
        old_dark = self.dark
        changed = validated != self._mode
        self._mode = validated
        self._save_setting(config.USER_CONF_THEME_MODE, validated)
        if changed:
            self.modeChanged.emit()
        if self.dark != old_dark:
            self.darkChanged.emit()
            self.accentColorChanged.emit()

    mode = Property(str, get_mode, set_mode, notify=modeChanged)

    def get_dark(self) -> bool:
        if self._mode == "dark":
            return True
        if self._mode == "light":
            return False
        return self._system_dark

    dark = Property(bool, get_dark, notify=darkChanged)

    def get_accent(self) -> str:
        return self._accent

    def set_accent(self, value: str) -> None:
        validated = self._validate_accent(value)
        changed = validated != self._accent
        self._accent = validated
        self._save_setting(config.USER_CONF_ACCENT, validated)
        if changed:
            self.accentChanged.emit()
            self.accentColorChanged.emit()

    accent = Property(str, get_accent, set_accent, notify=accentChanged)

    def get_accent_color(self) -> QColor:
        pair = config.THEME_ACCENTS.get(
            self._accent,
            config.THEME_ACCENTS[config.DEFAULT_THEME_ACCENT],
        )
        hex_color = pair["dark" if self.dark else "light"]
        return QColor(hex_color)

    accentColor = Property(QColor, get_accent_color, notify=accentColorChanged)

    def get_reduce_motion(self) -> bool:
        return self._reduce_motion

    def set_reduce_motion(self, value: bool) -> None:
        validated = self._validate_bool(value, "减少动效", config.DEFAULT_REDUCE_MOTION)
        changed = validated != self._reduce_motion
        self._reduce_motion = validated
        self._save_setting(config.USER_CONF_REDUCE_MOTION, validated)
        if changed:
            self.reduceMotionChanged.emit()

    reduceMotion = Property(bool, get_reduce_motion, set_reduce_motion, notify=reduceMotionChanged)

    def get_reduce_transparency(self) -> bool:
        return self._reduce_transparency

    def set_reduce_transparency(self, value: bool) -> None:
        validated = self._validate_bool(
            value, "减少透明度", config.DEFAULT_REDUCE_TRANSPARENCY
        )
        changed = validated != self._reduce_transparency
        self._reduce_transparency = validated
        self._save_setting(config.USER_CONF_REDUCE_TRANSPARENCY, validated)
        if changed:
            self.reduceTransparencyChanged.emit()

    reduceTransparency = Property(
        bool,
        get_reduce_transparency,
        set_reduce_transparency,
        notify=reduceTransparencyChanged,
    )

    def get_liquid_optics(self) -> bool:
        return self._liquid_optics

    def set_liquid_optics(self, value: bool) -> None:
        validated = self._validate_bool(
            value, "实时光学交互", config.DEFAULT_LIQUID_OPTICS
        )
        changed = validated != self._liquid_optics
        self._liquid_optics = validated
        self._save_setting(config.USER_CONF_LIQUID_OPTICS, validated)
        if changed:
            self.liquidOpticsChanged.emit()

    liquidOptics = Property(
        bool,
        get_liquid_optics,
        set_liquid_optics,
        notify=liquidOpticsChanged,
    )

    def get_performance_mode(self) -> bool:
        return self._performance_mode

    def set_performance_mode(self, value: bool) -> None:
        validated = self._validate_bool(
            value, "性能模式", config.DEFAULT_PERFORMANCE_MODE
        )
        changed = validated != self._performance_mode
        self._performance_mode = validated
        self._save_setting(config.USER_CONF_PERFORMANCE_MODE, validated)
        if changed:
            self.performanceModeChanged.emit()

    performanceMode = Property(
        bool,
        get_performance_mode,
        set_performance_mode,
        notify=performanceModeChanged,
    )

    @staticmethod
    def _validate_secondary_backdrop_mode(value: object) -> str:
        if isinstance(value, str) and value in config.SECONDARY_BACKDROP_MODES:
            return value
        logger.warning(
            "无效的非资料库底图模式 '%s'，已回落为 '%s'",
            value,
            config.DEFAULT_SECONDARY_BACKDROP_MODE,
        )
        return config.DEFAULT_SECONDARY_BACKDROP_MODE

    def get_secondary_backdrop_mode(self) -> str:
        return self._secondary_backdrop_mode

    def set_secondary_backdrop_mode(self, value: str) -> None:
        validated = self._validate_secondary_backdrop_mode(value)
        changed = validated != self._secondary_backdrop_mode
        self._secondary_backdrop_mode = validated
        self._save_setting(config.USER_CONF_SECONDARY_BACKDROP_MODE, validated)
        if changed:
            self.secondaryBackdropModeChanged.emit()

    secondaryBackdropMode = Property(
        str,
        get_secondary_backdrop_mode,
        set_secondary_backdrop_mode,
        notify=secondaryBackdropModeChanged,
    )

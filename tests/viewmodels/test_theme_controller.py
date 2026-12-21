import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from core import config
from core.settings_manager import SettingsManager
from viewmodels.theme_controller import ThemeController


def test_defaults_and_mode_switching(qapp):
    ctrl = ThemeController(persist=False)
    assert ctrl.mode == "system"
    assert ctrl.accent == "blue"
    assert ctrl.accentColor == QColor("#007AFF")
    assert ctrl.reduceMotion is False
    assert ctrl.reduceTransparency is False

    mode_signals = []
    dark_signals = []
    accent_color_signals = []
    ctrl.modeChanged.connect(lambda: mode_signals.append(ctrl.mode))
    ctrl.darkChanged.connect(lambda: dark_signals.append(ctrl.dark))
    ctrl.accentColorChanged.connect(lambda: accent_color_signals.append(ctrl.accentColor))

    ctrl.set_mode("dark")
    assert ctrl.mode == "dark"
    assert ctrl.dark is True
    assert ctrl.accentColor == QColor("#0A84FF")
    assert mode_signals == ["dark"]
    assert accent_color_signals[-1] == QColor("#0A84FF")

    ctrl.set_mode("light")
    assert ctrl.mode == "light"
    assert ctrl.dark is False
    assert ctrl.accentColor == QColor("#007AFF")
    assert dark_signals[-1] is False
    assert accent_color_signals[-1] == QColor("#007AFF")


def test_system_color_scheme_change(qapp):
    ctrl = ThemeController(persist=False)
    ctrl.set_mode("system")

    dark_events = []
    color_events = []
    ctrl.darkChanged.connect(lambda: dark_events.append(ctrl.dark))
    ctrl.accentColorChanged.connect(lambda: color_events.append(ctrl.accentColor))

    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Dark)
    assert ctrl.dark is True
    assert ctrl.accentColor == QColor("#0A84FF")
    assert dark_events[-1] is True
    assert color_events[-1] == QColor("#0A84FF")

    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Light)
    assert ctrl.dark is False
    assert ctrl.accentColor == QColor("#007AFF")
    assert dark_events[-1] is False
    assert color_events[-1] == QColor("#007AFF")

    # 显式指定亮/暗时，系统配色变化不应覆盖当前 dark 状态
    ctrl.set_mode("dark")
    count_before = len(dark_events)
    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Dark)
    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Light)
    assert ctrl.dark is True
    assert len(dark_events) == count_before


def test_persistence_and_reload(qapp):
    settings = SettingsManager()
    ctrl = ThemeController(settings=settings, persist=True)
    ctrl.set_mode("dark")
    ctrl.set_accent("purple")
    ctrl.set_reduce_motion(True)
    ctrl.set_reduce_transparency(True)
    ctrl.set_liquid_optics(False)
    ctrl.set_performance_mode(True)
    ctrl.set_secondary_backdrop_mode("last_cover")

    assert settings.get(config.USER_CONF_THEME_MODE) == "dark"
    assert settings.get(config.USER_CONF_ACCENT) == "purple"
    assert settings.get(config.USER_CONF_REDUCE_MOTION) is True
    assert settings.get(config.USER_CONF_REDUCE_TRANSPARENCY) is True
    assert settings.get(config.USER_CONF_LIQUID_OPTICS) is False
    assert settings.get(config.USER_CONF_PERFORMANCE_MODE) is True
    assert settings.get(config.USER_CONF_SECONDARY_BACKDROP_MODE) == "last_cover"

    reloaded = ThemeController(settings=SettingsManager(), persist=True)
    assert reloaded.mode == "dark"
    assert reloaded.dark is True
    assert reloaded.accent == "purple"
    assert reloaded.accentColor == QColor("#BF5AF2")
    assert reloaded.reduceMotion is True
    assert reloaded.reduceTransparency is True
    assert reloaded.liquidOptics is False
    assert reloaded.performanceMode is True
    assert reloaded.secondaryBackdropMode == "last_cover"

    # persist=False 时修改不应写入磁盘配置
    ephemeral = ThemeController(settings=settings, persist=False)
    ephemeral.set_mode("light")
    ephemeral.set_reduce_transparency(False)
    assert settings.get(config.USER_CONF_THEME_MODE) == "dark"
    assert settings.get(config.USER_CONF_REDUCE_TRANSPARENCY) is True


def test_invalid_and_legacy_values_fallback_with_warning(qapp, caplog):
    settings = SettingsManager()
    settings.set(config.USER_CONF_THEME_MODE, "sepia")
    settings.set(config.USER_CONF_ACCENT, "rose")
    settings.set(config.USER_CONF_REDUCE_MOTION, "yes")
    settings.set(config.USER_CONF_REDUCE_TRANSPARENCY, 1)
    settings.set(config.USER_CONF_LIQUID_OPTICS, 0)
    settings.set(config.USER_CONF_PERFORMANCE_MODE, "on")
    settings.set(config.USER_CONF_SECONDARY_BACKDROP_MODE, "photo")

    with caplog.at_level(logging.WARNING):
        ctrl = ThemeController(settings=settings, persist=True)

    assert ctrl.mode == config.DEFAULT_THEME_MODE
    assert ctrl.accent == config.DEFAULT_THEME_ACCENT
    assert ctrl.reduceMotion is config.DEFAULT_REDUCE_MOTION
    assert ctrl.reduceTransparency is config.DEFAULT_REDUCE_TRANSPARENCY
    assert ctrl.liquidOptics is config.DEFAULT_LIQUID_OPTICS
    assert ctrl.performanceMode is config.DEFAULT_PERFORMANCE_MODE
    assert ctrl.secondaryBackdropMode == config.DEFAULT_SECONDARY_BACKDROP_MODE
    assert len(caplog.records) >= 7

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        ctrl.set_mode("invalid-mode")
        ctrl.set_accent("indigo")
        ctrl.set_reduce_motion("not-a-bool")  # type: ignore[arg-type]
        ctrl.set_reduce_transparency("not-a-bool")  # type: ignore[arg-type]
        ctrl.set_performance_mode("not-a-bool")  # type: ignore[arg-type]
        ctrl.set_secondary_backdrop_mode("invalid-backdrop")

    assert ctrl.mode == config.DEFAULT_THEME_MODE
    assert ctrl.accent == config.DEFAULT_THEME_ACCENT
    assert ctrl.reduceMotion is config.DEFAULT_REDUCE_MOTION
    assert ctrl.reduceTransparency is config.DEFAULT_REDUCE_TRANSPARENCY
    assert ctrl.performanceMode is config.DEFAULT_PERFORMANCE_MODE
    assert ctrl.secondaryBackdropMode == config.DEFAULT_SECONDARY_BACKDROP_MODE
    assert len(caplog.records) >= 6

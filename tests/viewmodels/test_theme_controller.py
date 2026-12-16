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
    assert ctrl.accentColor == QColor("#2563EB")
    assert ctrl.reduceMotion is False

    mode_signals = []
    dark_signals = []
    ctrl.modeChanged.connect(lambda: mode_signals.append(ctrl.mode))
    ctrl.darkChanged.connect(lambda: dark_signals.append(ctrl.dark))

    ctrl.set_mode("dark")
    assert ctrl.mode == "dark"
    assert ctrl.dark is True
    assert mode_signals == ["dark"]

    ctrl.set_mode("light")
    assert ctrl.mode == "light"
    assert ctrl.dark is False
    assert dark_signals[-1] is False


def test_system_color_scheme_change(qapp):
    ctrl = ThemeController(persist=False)
    ctrl.set_mode("system")

    dark_events = []
    ctrl.darkChanged.connect(lambda: dark_events.append(ctrl.dark))

    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Dark)
    assert ctrl.dark is True
    assert dark_events[-1] is True

    ctrl._on_system_color_scheme_changed(Qt.ColorScheme.Light)
    assert ctrl.dark is False
    assert dark_events[-1] is False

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
    ctrl.set_accent("rose")
    ctrl.set_reduce_motion(True)

    assert settings.get(config.USER_CONF_THEME_MODE) == "dark"
    assert settings.get(config.USER_CONF_ACCENT) == "rose"
    assert settings.get(config.USER_CONF_REDUCE_MOTION) is True

    reloaded = ThemeController(settings=SettingsManager(), persist=True)
    assert reloaded.mode == "dark"
    assert reloaded.dark is True
    assert reloaded.accent == "rose"
    assert reloaded.accentColor == QColor("#E11D48")
    assert reloaded.reduceMotion is True

    # persist=False 时修改不应写入磁盘配置
    ephemeral = ThemeController(settings=settings, persist=False)
    ephemeral.set_mode("light")
    assert settings.get(config.USER_CONF_THEME_MODE) == "dark"


def test_invalid_values_fallback_with_warning(qapp, caplog):
    settings = SettingsManager()
    settings.set(config.USER_CONF_THEME_MODE, "sepia")
    settings.set(config.USER_CONF_ACCENT, "neon")
    settings.set(config.USER_CONF_REDUCE_MOTION, "yes")

    with caplog.at_level(logging.WARNING):
        ctrl = ThemeController(settings=settings, persist=True)

    assert ctrl.mode == config.DEFAULT_THEME_MODE
    assert ctrl.accent == config.DEFAULT_THEME_ACCENT
    assert ctrl.reduceMotion is config.DEFAULT_REDUCE_MOTION
    assert len(caplog.records) >= 3

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        ctrl.set_mode("invalid-mode")
        ctrl.set_accent("invalid-accent")
        ctrl.set_reduce_motion("not-a-bool")  # type: ignore[arg-type]

    assert ctrl.mode == config.DEFAULT_THEME_MODE
    assert ctrl.accent == config.DEFAULT_THEME_ACCENT
    assert ctrl.reduceMotion is config.DEFAULT_REDUCE_MOTION
    assert len(caplog.records) >= 3

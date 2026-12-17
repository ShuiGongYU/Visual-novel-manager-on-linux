import os

import launcher
from core import config
from core.settings_manager import SettingsManager


def test_scale_env_set_from_settings_when_unset(monkeypatch):
    # 先 setenv 再 delenv，保证测试结束时环境恢复为未设置
    monkeypatch.setenv("QT_SCALE_FACTOR", "x")
    monkeypatch.delenv("QT_SCALE_FACTOR")
    SettingsManager().set(config.USER_CONF_UI_ZOOM, 1.25)

    assert launcher.apply_ui_scale_env(SettingsManager()) is True

    assert os.environ["QT_SCALE_FACTOR"] == "1.25"


def test_scale_env_falls_back_to_one_for_invalid_value(monkeypatch):
    # 先 setenv 再 delenv，保证测试结束时环境恢复为未设置
    monkeypatch.setenv("QT_SCALE_FACTOR", "x")
    monkeypatch.delenv("QT_SCALE_FACTOR")
    SettingsManager().set(config.USER_CONF_UI_ZOOM, "huge")

    assert launcher.apply_ui_scale_env(SettingsManager()) is False
    assert "QT_SCALE_FACTOR" not in os.environ


def test_scale_env_keeps_user_defined_value(monkeypatch):
    monkeypatch.setenv("QT_SCALE_FACTOR", "2")
    SettingsManager().set(config.USER_CONF_UI_ZOOM, 0.7)

    assert launcher.apply_ui_scale_env(SettingsManager()) is False
    assert os.environ["QT_SCALE_FACTOR"] == "2"

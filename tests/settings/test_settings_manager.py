import json
from core.settings_manager import SettingsManager


def test_settings_manager_is_singleton():
    s1 = SettingsManager()
    s2 = SettingsManager()
    assert s1 is s2


def test_settings_manager_get_set_remove_and_persistence():
    sm = SettingsManager()
    assert sm.get("missing", "fallback") == "fallback"

    sm.set("language", "zh_CN")
    sm.set("ui_zoom", 1.25)
    assert sm.SETTINGS_FILE.exists()

    # 重置单例以验证从磁盘重新加载
    SettingsManager._instance = None
    SettingsManager._settings = {}
    sm_reloaded = SettingsManager()
    assert sm_reloaded.get("language") == "zh_CN"
    assert sm_reloaded.get("ui_zoom") == 1.25

    sm_reloaded.remove("ui_zoom")
    assert sm_reloaded.get("ui_zoom") is None
    raw = json.loads(sm_reloaded.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert "ui_zoom" not in raw


def test_settings_manager_deferred_set_and_flush():
    sm = SettingsManager()
    sm.set_deferred("a", 1)
    sm.set_deferred("b", 2)
    assert not sm.SETTINGS_FILE.exists()

    sm.flush()
    assert sm.SETTINGS_FILE.exists()
    raw = json.loads(sm.SETTINGS_FILE.read_text(encoding="utf-8"))
    assert raw == {"a": 1, "b": 2}


def test_settings_manager_corrupt_json_falls_back_to_empty():
    SettingsManager.SETTINGS_FILE.write_text("{corrupt json", encoding="utf-8")
    sm = SettingsManager()
    assert sm.get("anything") is None
    assert sm._settings == {}

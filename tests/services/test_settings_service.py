import json
from pathlib import Path

import pytest

from core import config
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services import settings_service
from services.settings_service import SettingsService


def test_validate_types_ranges_and_choices():
    assert SettingsService.validate("gamescope_enabled", True) is True
    with pytest.raises(ValueError):
        SettingsService.validate("gamescope_enabled", 1)
    with pytest.raises(ValueError):
        SettingsService.validate("gamescope_params", 5)
    with pytest.raises(ValueError):
        SettingsService.validate("not_a_key", True)

    assert SettingsService.validate("timetracker.afk_timer", 30) == 30
    assert SettingsService.validate("timetracker.afk_timer", 30.0) == 30
    with pytest.raises(ValueError):
        SettingsService.validate("timetracker.afk_timer", 1000)
    with pytest.raises(ValueError):
        SettingsService.validate("timetracker.afk_timer", -1)
    with pytest.raises(ValueError):
        SettingsService.validate("timetracker.afk_timer", 1.5)
    with pytest.raises(ValueError):
        SettingsService.validate("timetracker.afk_timer", True)
    # 定期保存间隔下限为 1
    with pytest.raises(ValueError):
        SettingsService.validate("timetracker.log_periodic_save", 0)

    assert SettingsService.validate("name_autocomplete", "sgdb") == "sgdb"
    with pytest.raises(ValueError):
        SettingsService.validate("name_autocomplete", "other")

    # 凭据去除首尾空白
    assert SettingsService.validate("savedata_management.gdrive_client_id", "  abc \n") == "abc"


def test_write_nested_keys_keep_siblings_and_read_defaults():
    settings = SettingsManager()
    settings.set(config.USER_CONF_TIMETRACKER, {"extra": 1, "timetracking": False})

    SettingsService.write(settings, "timetracker.timetracking", True)
    SettingsService.write(settings, "timetracker.afk_timer", 12)
    stored = settings.get(config.USER_CONF_TIMETRACKER)
    assert stored == {"extra": 1, "timetracking": True, "afk_timer": 12}

    assert SettingsService.read(settings, "timetracker.autostart") is True
    assert SettingsService.read(settings, "timetracker.log_periodic_save") == 3
    assert SettingsService.read(settings, "log_wine") is True
    assert SettingsService.read(settings, "name_autocomplete") == "vndb"
    assert SettingsService.read(settings, config.USER_CONF_COVERS_PATH) == str(config.COVERS_DIR)

    # 父键不是字典或存储值类型非法时回退默认值
    settings.set(config.USER_CONF_SAVEDATA, "broken")
    assert SettingsService.read(settings, "savedata_management.enabled") is False
    settings.set("name_autocomplete", "bogus")
    assert SettingsService.read(settings, "name_autocomplete") == "vndb"
    settings.set(config.USER_CONF_LOG_LEVEL, "debug")
    assert SettingsService.read(settings, config.USER_CONF_LOG_LEVEL) == "DEBUG"

    # 写入落盘
    on_disk = json.loads(Path(SettingsManager.SETTINGS_FILE).read_text(encoding="utf-8"))
    assert on_disk["timetracker"]["afk_timer"] == 12


def test_plain_flag_marks_side_effect_keys():
    assert SettingsService.is_plain("gamescope_enabled")
    assert SettingsService.is_plain("emulation_management.psx_path")
    for path in (
        config.USER_CONF_LOG_LEVEL,
        config.USER_CONF_LANGUAGE,
        config.USER_CONF_UI_ZOOM,
        config.USER_CONF_PREFIXES_PATH,
        "savedata_management.gdrive_client_secret",
    ):
        assert not SettingsService.is_plain(path)


def test_move_directory_without_moving_only_writes_setting(tmp_path):
    old = tmp_path / "old"
    new = tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / "keep.txt").write_text("x", encoding="utf-8")

    error = SettingsService.move_directory(config.USER_CONF_COVERS_PATH, str(old), str(new), False)
    assert error == ""
    assert SettingsManager().get(config.USER_CONF_COVERS_PATH) == str(new)
    assert (old / "keep.txt").exists()


def test_move_directory_moves_contents_and_relocates_prefix_metadata(tmp_path, monkeypatch):
    old = tmp_path / "old_prefixes"
    new = tmp_path / "new_prefixes"
    (old / "pfx").mkdir(parents=True)
    new.mkdir()
    (old / "pfx" / "system.reg").write_text("reg", encoding="utf-8")
    config.PREFIXES_DATA.write_text(
        json.dumps({"pfx": {"name": "pfx", "path": str(old / "pfx"), "runner": ""}}),
        encoding="utf-8",
    )

    error = SettingsService.move_directory(config.USER_CONF_PREFIXES_PATH, str(old), str(new), True)
    assert error == ""
    assert (new / "pfx" / "system.reg").exists()
    assert not (old / "pfx").exists()
    assert PrefixManager.get_prefix_json()["pfx"]["path"] == str((new / "pfx").resolve())
    assert SettingsManager().get(config.USER_CONF_PREFIXES_PATH) == str(new)

    # 非 prefix / runner 目录不触发元数据重写
    calls = []
    monkeypatch.setattr(PrefixManager, "relocate_metadata_paths", lambda *a: calls.append(a))
    covers_old = tmp_path / "covers_old"
    covers_old.mkdir()
    (covers_old / "a.png").write_bytes(b"x")
    covers_new = tmp_path / "covers_new"
    covers_new.mkdir()
    SettingsService.move_directory(config.USER_CONF_COVERS_PATH, str(covers_old), str(covers_new), True)
    assert calls == []
    assert (covers_new / "a.png").exists()


def test_move_directory_failure_reports_error_but_still_saves_path(tmp_path, monkeypatch):
    monkeypatch.setattr(SystemUtils, "move_directory_contents", staticmethod(lambda old, new: False))
    error = SettingsService.move_directory(
        config.USER_CONF_COVERS_PATH, str(tmp_path / "a"), str(tmp_path / "b"), True
    )
    assert "Failed to move some files" in error
    assert SettingsManager().get(config.USER_CONF_COVERS_PATH) == str(tmp_path / "b")


def test_move_directory_rejects_unknown_key_and_empty_path(tmp_path):
    with pytest.raises(ValueError):
        SettingsService.move_directory("font_folder", "", str(tmp_path), False)
    with pytest.raises(ValueError):
        SettingsService.move_directory(config.USER_CONF_COVERS_PATH, str(tmp_path), "   ", False)
    assert SettingsManager().get(config.USER_CONF_COVERS_PATH) is None


def test_delete_covers_removes_images_only_and_rejects_empty_folder(tmp_path):
    folder = tmp_path / "covers_case"
    folder.mkdir()
    for name in ("a.jpg", "b.PNG", "c.png", "keep.txt"):
        (folder / name).write_bytes(b"x")
    SettingsService.delete_covers(str(folder))
    assert sorted(p.name for p in folder.iterdir()) == ["keep.txt"]

    with pytest.raises(ValueError):
        SettingsService.delete_covers("  ")


def test_apply_log_level_writes_setting_and_reconfigures_logging(monkeypatch):
    applied = []
    monkeypatch.setattr(settings_service, "set_log_level", lambda level: applied.append(level))

    assert SettingsService.apply_log_level("debug") == "DEBUG"
    assert applied == ["DEBUG"]
    assert config.LOG_LEVEL == "DEBUG"
    assert SettingsManager().get(config.USER_CONF_LOG_LEVEL) == "DEBUG"

    assert SettingsService.apply_log_level("warning") == "WARNING"
    assert applied == ["DEBUG", "WARNING"]
    assert SettingsManager().get(config.USER_CONF_LOG_LEVEL) == "WARNING"

    with pytest.raises(ValueError):
        SettingsService.apply_log_level("TRACE")
    assert applied == ["DEBUG", "WARNING"]


@pytest.mark.parametrize(
    "stored, expected",
    [
        (1.25, 1.25),
        (1, 1.0),
        (0.1, 0.7),
        (5, 1.75),
        (1.12, 1.1),
        ("1.5", 1.0),
        (None, 1.0),
        (True, 1.0),
        (float("nan"), 1.0),
        (float("inf"), 1.0),
    ],
)
def test_ui_scale_factor_clamps_to_steps_and_falls_back(stored, expected):
    settings = SettingsManager()
    settings.set(config.USER_CONF_UI_ZOOM, stored)
    assert SettingsService.ui_scale_factor(settings) == expected
    assert SettingsService.ui_scale_factor(settings) in settings_service.ZOOM_STEPS

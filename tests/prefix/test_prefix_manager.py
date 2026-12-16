import json
import pytest
import config
from execution_manager import ExecutionManager
from game_manager import GameManager
from model.game_card import GameCard
from prefix_manager import PrefixManager
from settings_manager import SettingsManager
from system_utils import SystemUtils


def _write_prefixes(data: dict):
    config.PREFIXES_DATA.write_text(json.dumps(data, indent=4), encoding="utf-8")


def test_get_prefix_json_and_info_missing_and_present():
    assert PrefixManager.get_prefix_json() == {}
    assert PrefixManager.get_prefix_info("missing") is None

    _write_prefixes({"p1": {"name": "p1", "path": "/tmp/p1", "runner": "/r", "type": "wine"}})
    assert PrefixManager.get_prefix_json()["p1"]["type"] == "wine"
    assert PrefixManager.get_prefix_info("p1")["path"] == "/tmp/p1"


def test_get_all_prefixes_orders_real_reversed_then_emulation_then_native():
    _write_prefixes(
        {
            "first": {"name": "first", "path": "/p/first", "runner": "/r", "type": "wine"},
            "second": {"name": "second", "path": "/p/second", "runner": "/r", "type": "proton"},
        }
    )
    SettingsManager().set(
        config.USER_CONF_EMULATION,
        {config.USER_CONF_EMULATION_PS2_PATH: "/usr/bin/pcsx2"},
    )

    all_prefixes = PrefixManager.get_all_prefixes()
    keys = list(all_prefixes.keys())
    assert keys == ["second", "first", "PS2", config.NATIVE_PREFIX_NAME]
    assert all_prefixes[config.NATIVE_PREFIX_NAME] == {"type": config.NATIVE, "virtual": True}
    assert all_prefixes["PS2"]["type"] == config.EMULATION_PS2


def test_virtual_prefix_helpers_and_is_wine_game():
    _write_prefixes(
        {
            "wine-p": {"name": "wine-p", "path": "/p/w", "runner": "/r", "type": "wine"},
            "proton-p": {"name": "proton-p", "path": "/p/p", "runner": "/r", "type": "proton"},
        }
    )
    assert PrefixManager.is_virtual_prefix_name("Native") is True
    assert PrefixManager.is_virtual_prefix_name("PC-98") is True
    assert PrefixManager.is_virtual_prefix_name("PS2") is True
    assert PrefixManager.is_virtual_prefix_name("wine-p") is False

    assert PrefixManager.get_prefix_type("wine-p") == "wine"
    assert PrefixManager.get_prefix_type("Native") == "native"
    assert PrefixManager.get_prefix_type("unknown") is None

    assert PrefixManager.is_wine_game(GameCard(name="g1", path="/a", prefix="wine-p", vndb="")) is True
    assert PrefixManager.is_wine_game(GameCard(name="g2", path="/a", prefix="proton-p", vndb="")) is True
    assert PrefixManager.is_wine_game(GameCard(name="g3", path="/a", prefix="Native", vndb="")) is False


def test_relocate_metadata_paths_updates_subpaths_only(tmp_path):
    old_base = tmp_path / "old_base"
    new_base = tmp_path / "new_base"
    other_base = tmp_path / "other"

    _write_prefixes(
        {
            "p1": {
                "name": "p1",
                "path": str(old_base / "prefixes" / "p1"),
                "runner": str(old_base / "runners" / "wine-10"),
                "type": "wine",
            },
            "p2": {
                "name": "p2",
                "path": str(other_base / "p2"),
                "runner": str(other_base / "proton"),
                "type": "proton",
            },
        }
    )

    PrefixManager.relocate_metadata_paths(str(old_base), str(new_base))
    updated = PrefixManager.get_prefix_json()
    assert updated["p1"]["path"] == str(new_base.resolve() / "prefixes" / "p1")
    assert updated["p1"]["runner"] == str(new_base.resolve() / "runners" / "wine-10")
    assert updated["p2"]["path"] == str(other_base / "p2")


def test_create_prefix_invokes_wineboot_with_expected_cmd_and_env(tmp_path, monkeypatch):
    runner = tmp_path / "wine-10"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env), kwargs)),
    )

    pm = PrefixManager("my-wine")
    assert pm.create_prefix(str(runner), threetwop=True) is True

    assert len(calls) == 1
    cmd, env, kwargs = calls[0]
    assert cmd == [str(runner / "bin" / "wine"), "wineboot", "-u"]
    assert env["WINEPREFIX"] == str(pm.prefix_path)
    assert env["WINEARCH"] == "win32"
    assert kwargs["wait"] is True

    saved = PrefixManager.get_prefix_info("my-wine")
    assert saved["type"] == "wine"
    assert saved["threetwop"] is True


def test_create_prefix_proton_uses_umu_run_and_rejects_virtual_name(tmp_path, monkeypatch):
    proton_runner = tmp_path / "GE-Proton9-20"
    proton_runner.mkdir()
    (proton_runner / "proton").touch()

    monkeypatch.setattr(SystemUtils, "get_tool_path", lambda tool: f"/usr/bin/{tool}")
    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env))),
    )

    pm = PrefixManager("my-proton")
    assert pm.create_prefix(str(proton_runner)) is True
    cmd, env = calls[0]
    assert cmd == ["/usr/bin/umu-run", "wineboot", "-u"]
    assert env["PROTONPATH"] == str(proton_runner)
    assert env["GAMEID"] == "umu-default"

    with pytest.raises(RuntimeError, match="reserved"):
        PrefixManager("Native").create_prefix(str(proton_runner))


def test_create_prefix_cleans_zombie_dir_on_failure(tmp_path, monkeypatch):
    runner = tmp_path / "wine-10"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    def fail_run(*args, **kwargs):
        raise OSError("wineboot crashed")

    monkeypatch.setattr(ExecutionManager, "run", fail_run)

    pm = PrefixManager("zombie")
    with pytest.raises(RuntimeError, match="Creation failed"):
        pm.create_prefix(str(runner))
    assert not pm.prefix_path.exists()


def test_delete_prefix_removes_directory_and_json_entry(tmp_path):
    prefix_dir = config.PREFIXES_DIR / "del-me"
    prefix_dir.mkdir(parents=True)
    (prefix_dir / "drive_c").mkdir()
    _write_prefixes({"del-me": {"name": "del-me", "path": str(prefix_dir), "runner": "/r", "type": "wine"}})

    pm = PrefixManager("del-me")
    assert pm.delete_prefix() is True
    assert not prefix_dir.exists()
    assert PrefixManager.get_prefix_info("del-me") is None


def test_rename_prefix_updates_json_key_and_game_references(tmp_path):
    old_dir = config.PREFIXES_DIR / "old-name"
    old_dir.mkdir(parents=True)
    _write_prefixes({"old-name": {"name": "old-name", "path": str(old_dir), "runner": "/r", "type": "wine"}})
    GameManager.add_game("/games/g.exe", "G1", "old-name", "v1")

    pm = PrefixManager("old-name")
    assert pm.rename_prefix("Native") is False
    assert pm.rename_prefix("new-name") is True
    assert (config.PREFIXES_DIR / "new-name").exists()
    assert PrefixManager.get_prefix_info("old-name") is None
    assert PrefixManager.get_prefix_info("new-name")["name"] == "new-name"
    assert GameManager.get_game("G1").prefix == "new-name"


@pytest.mark.xfail(
    strict=True,
    reason="prefix_manager.py:341 误写为类型注解 `prefix_data['path']: str(new_path)` 而非赋值，导致 JSON 中 path 未更新",
)
def test_rename_prefix_updates_path_in_json(tmp_path):
    old_dir = config.PREFIXES_DIR / "old-p"
    old_dir.mkdir(parents=True)
    _write_prefixes({"old-p": {"name": "old-p", "path": str(old_dir), "runner": "/r", "type": "wine"}})

    pm = PrefixManager("old-p")
    pm.rename_prefix("new-p")
    assert PrefixManager.get_prefix_info("new-p")["path"] == str(config.PREFIXES_DIR / "new-p")


@pytest.mark.parametrize(
    ("height", "disable", "expected_dpi"),
    [
        (1080, False, None),
        (1200, False, "144"),
        (1440, False, "168"),
        (1080, True, "96"),
    ],
)
def test_set_prefix_dpi_thresholds(tmp_path, monkeypatch, height, disable, expected_dpi):
    prefix_dir = config.PREFIXES_DIR / "dpi-p"
    prefix_dir.mkdir(parents=True)
    _write_prefixes({"dpi-p": {"name": "dpi-p", "path": str(prefix_dir), "runner": str(tmp_path / "wine"), "type": "wine"}})

    monkeypatch.setattr(SystemUtils, "get_mainscreen_resolution", lambda: (2560, height))
    calls = []
    monkeypatch.setattr(ExecutionManager, "run", lambda cmd, env, **kwargs: calls.append(cmd))

    pm = PrefixManager("dpi-p")
    pm.set_prefix_dpi(disable=disable)

    if expected_dpi is None:
        assert calls == []
    else:
        assert len(calls) == 1
        assert expected_dpi in calls[0]

import json
import shutil
import stat

import pytest
from core import config
from core.game_manager import GameManager
from core.launchers.launcher_emulator_game import LauncherEmulatorGame
from core.launchers.launcher_factory import create_launcher
from core.launchers.launcher_native_game import LauncherNativeGame
from core.launchers.launcher_wine_game import LauncherWineGame
from core.model.game_card import GameCard, GameScope
from core.prefix_runtime import SESSION_WAIT_SCRIPT
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils


def _write_prefixes(data: dict):
    config.PREFIXES_DATA.write_text(json.dumps(data, indent=4), encoding="utf-8")


def test_create_launcher_dispatches_by_prefix_type():
    _write_prefixes(
        {
            "p-wine": {"path": "/p/w", "runner": "/r/w", "type": "wine"},
            "p-proton": {"path": "/p/p", "runner": "/r/p", "type": "proton"},
            "p-notype": {"path": "/p/n", "runner": "/r/n"},
            "p-unknown": {"path": "/p/u", "runner": "/r/u", "type": "dosbox-x"},
        }
    )
    SettingsManager().set(
        config.USER_CONF_EMULATION,
        {config.USER_CONF_EMULATION_PS2_PATH: "/usr/bin/pcsx2"},
    )

    GameManager.add_game("/g/1.exe", "WineGame", "p-wine", "v1")
    GameManager.add_game("/g/2.exe", "ProtonGame", "p-proton", "v2")
    GameManager.add_game("/g/3.exe", "NoTypeGame", "p-notype", "v3")
    GameManager.add_game("/g/native", "NativeGame", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.add_game("/g/ps2.iso", "PS2Game", "PS2", "v5")
    GameManager.add_game("/g/u.exe", "UnknownTypeGame", "p-unknown", "v6")
    GameManager.add_game("/g/miss.exe", "MissingPrefixGame", "no-such-prefix", "v7")

    assert isinstance(create_launcher("WineGame"), LauncherWineGame)
    assert isinstance(create_launcher("ProtonGame"), LauncherWineGame)
    assert isinstance(create_launcher("NoTypeGame"), LauncherWineGame)
    assert isinstance(create_launcher("NativeGame"), LauncherNativeGame)
    assert isinstance(create_launcher("PS2Game"), LauncherEmulatorGame)

    with pytest.raises(ValueError, match="Unsupported prefix type"):
        create_launcher("UnknownTypeGame")

    with pytest.raises(ValueError, match="not found in registry"):
        create_launcher("NoSuchGame")

    with pytest.raises(ValueError, match="Prefix for"):
        create_launcher("MissingPrefixGame")


def test_wine_launcher_prepare_environment_builds_cmd_env_and_wrappers(tmp_path, monkeypatch):
    wine_runner = tmp_path / "wine-10"
    (wine_runner / "bin").mkdir(parents=True)
    wine_bin = wine_runner / "bin" / "wine"
    wine_bin.touch()

    prefix_dir = tmp_path / "prefixes" / "p-wine"
    prefix_dir.mkdir(parents=True)
    game_exe = tmp_path / "games" / "VN" / "game.exe"
    game_exe.parent.mkdir(parents=True)
    game_exe.touch()

    monkeypatch.setenv("APPDIR", "/tmp/.mount_vnmanager")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_vnmanager/usr/lib:/usr/lib")
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "native")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gamescope" if name == "gamescope" else None)

    card = GameCard(
        name="VN",
        path=str(game_exe),
        prefix="p-wine",
        vndb="v1",
        envvar={"LANG": "ja_JP.UTF-8", "WINEDLLOVERRIDES": "quartz=n"},
        dlloverride={"d3d9": "n,b"},
        arguments="/fullscreen",
        pre_launch_args="gamemoderun",
        gamescope=GameScope(enabled="true", parameters="-w 1920 -h 1080"),
    )
    launcher = LauncherWineGame("VN", card_override=card)
    launcher.prefix_info = {"path": str(prefix_dir), "runner": str(wine_runner), "type": "wine"}
    launcher.prepare_environment()

    assert launcher.is_proton is False
    assert launcher.env["WINEPREFIX"] == str(prefix_dir)
    assert launcher.env["WINE"] == str(wine_bin)
    assert launcher.env["LANG"] == "ja_JP.UTF-8"
    assert launcher.env["WINEDLLOVERRIDES"] == "quartz=n;d3d9=n,b"
    assert "APPDIR" not in launcher.env
    assert "LD_LIBRARY_PATH" not in launcher.env
    assert launcher.cmd == [
        "gamescope",
        "-w",
        "1920",
        "-h",
        "1080",
        "--",
        "sh",
        "-c",
        SESSION_WAIT_SCRIPT,
        "vnm-session-wait",
        "gamemoderun",
        str(wine_bin),
        str(game_exe),
        "/fullscreen",
    ]


def test_proton_launcher_prepare_environment_sets_umu_and_proton_env(tmp_path, monkeypatch):
    proton_runner = tmp_path / "GE-Proton9-20"
    proton_runner.mkdir()
    prefix_dir = tmp_path / "prefixes" / "p-proton"
    prefix_dir.mkdir(parents=True)
    game_exe = tmp_path / "game.exe"
    game_exe.touch()

    monkeypatch.setattr(SystemUtils, "get_tool_path", lambda name: "/usr/bin/umu-run")
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "native")

    card = GameCard(
        name="ProtonVN",
        path=str(game_exe),
        prefix="p-proton",
        vndb="v1",
        umu_gameid="umu-42",
        umu_store="steam",
    )
    launcher = LauncherWineGame("ProtonVN", card_override=card)
    launcher.prefix_info = {"path": str(prefix_dir), "runner": str(proton_runner), "type": "proton"}
    launcher.prepare_environment()

    assert launcher.is_proton is True
    assert launcher.env["PROTONPATH"] == str(proton_runner)
    assert launcher.env["GAMEID"] == "umu-42"
    assert launcher.env["STORE"] == "steam"
    assert launcher.cmd == ["/usr/bin/umu-run", str(game_exe)]


@pytest.mark.parametrize("lc_all", [None, "ja_JP.UTF-8"])
def test_steam_launch_drops_lc_all_whether_or_not_it_is_set(tmp_path, monkeypatch, lc_all):
    if lc_all is None:
        monkeypatch.delenv("LC_ALL", raising=False)
    else:
        monkeypatch.setenv("LC_ALL", lc_all)
    wine_bin = tmp_path / "wine-10" / "bin" / "wine"
    wine_bin.parent.mkdir(parents=True)
    wine_bin.touch()
    game_exe = tmp_path / "game.exe"
    game_exe.touch()

    card = GameCard(name="SteamVN", path=str(game_exe), prefix="p-wine", vndb="v1")
    launcher = LauncherWineGame("SteamVN", card_override=card, is_steam=True)
    launcher.prefix_info = {"path": str(tmp_path), "runner": str(tmp_path / "wine-10"), "type": "wine"}
    launcher.prepare_environment()

    assert "LC_ALL" not in launcher.env
    assert launcher.cmd == [str(wine_bin), str(game_exe)]


def test_native_launcher_prepare_environment_checks_executable_and_wraps_flatpak(tmp_path, monkeypatch):
    native_bin = tmp_path / "games" / "native_vn"
    native_bin.parent.mkdir(parents=True)
    native_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    card = GameCard(
        name="NativeVN",
        path=str(native_bin),
        prefix=config.NATIVE_PREFIX_NAME,
        vndb="v1",
        envvar={"SDL_VIDEODRIVER": "wayland"},
        arguments='--save "my slot"',
        pre_launch_args="mangohud",
    )
    launcher = LauncherNativeGame("NativeVN", card_override=card)

    # 非可执行文件应报错
    native_bin.chmod(0o644)
    with pytest.raises(ValueError, match="not executable"):
        launcher.prepare_environment()

    native_bin.chmod(native_bin.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "native")
    launcher.prepare_environment()
    assert launcher.cmd == ["mangohud", str(native_bin), "--save", "my slot"]
    assert launcher.env["SDL_VIDEODRIVER"] == "wayland"

    # Flatpak 模式下应包裹 flatpak-spawn --host
    monkeypatch.setattr(SystemUtils, "get_runtime_type", lambda: "flatpak")
    launcher.prepare_environment()
    assert launcher.cmd[:3] == ["flatpak-spawn", "--host", "--watch-bus"]
    assert "--env=SDL_VIDEODRIVER=wayland" in launcher.cmd
    assert launcher.cmd[-4:] == ["mangohud", str(native_bin), "--save", "my slot"]

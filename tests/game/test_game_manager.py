import json
import pytest
from core import config
from core.game_manager import GameManager


def test_add_get_and_list_games_with_cjk_names():
    GameManager.add_game("/games/clannad/clannad.exe", "CLANNAD クラナド", "vn-prefix", "v4")
    GameManager.add_game("/games/fate/fate.exe", "命运石之门", "vn-prefix", "v2002")

    raw_text = GameManager.GAME_FILE.read_text(encoding="utf-8")
    # 确认 ensure_ascii=False，中文/日文字符未被转义为 \uXXXX
    assert "クラナド" in raw_text
    assert "命运石之门" in raw_text

    card = GameManager.get_game("命运石之门")
    assert card is not None
    assert card.path == "/games/fate/fate.exe"
    assert card.vndb == "v2002"
    assert GameManager.get_game("NonExistent") is None

    all_games = GameManager.list_games()
    assert set(all_games.keys()) == {"CLANNAD クラナド", "命运石之门"}

    filtered = GameManager.list_games(name_query="clannad")
    assert list(filtered.keys()) == ["CLANNAD クラナド"]


def test_update_game_renames_key_and_keeps_fields(monkeypatch):
    GameManager.add_game("/games/a.exe", "OldTitle", "p1", "v1")
    GameManager.update_game(
        "OldTitle",
        {
            "name": "NewTitle",
            "umu-gameid": "umu-999",
            "gamescope": {"enabled": "true", "parameters": "-f"},
            "rtUpscaler": {"enabled": "true", "parameters": "--x2"},
            "savedata_path": "/games/save",
            "envvar": {"LANG": "ja_JP.UTF-8"},
        },
    )

    assert GameManager.get_game("OldTitle") is None
    updated = GameManager.get_game("NewTitle")
    assert updated is not None
    assert updated.umu_gameid == "umu-999"
    assert updated.gamescope.enabled == "true"
    assert updated.gamescope.parameters == "-f"
    assert updated.rtUpscaler.enabled == "true"
    assert updated.savedata_path == "/games/save"
    assert updated.envvar == {"LANG": "ja_JP.UTF-8"}


def test_update_game_resets_sync_manifest_when_savedata_changes(monkeypatch):
    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    config.GSYNC_METADATA.write_text(
        json.dumps({"GameA": {"save.dat": 123.0}}),
        encoding="utf-8",
    )

    GameManager.update_game("GameA", {"savedata_path": "/games/new_save"})
    metadata = json.loads(config.GSYNC_METADATA.read_text(encoding="utf-8"))
    assert "GameA" not in metadata


def test_update_game_missing_game_is_noop():
    GameManager.update_game("Missing", {"path": "/x"})
    assert GameManager.list_games() == {}


def test_delete_game_success_and_missing_raises():
    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    assert GameManager.delete_game("GameA") is True
    assert GameManager.get_game("GameA") is None

    with pytest.raises(RuntimeError, match="not found"):
        GameManager.delete_game("GameA")


def test_duplicate_game_generates_unique_names_and_resets_last_played():
    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    GameManager.update_game("GameA", {"last_played": "2026-01-01 00:00:00"})

    assert GameManager.duplicate_game("GameA") is True
    assert GameManager.duplicate_game("GameA") is True

    games = GameManager.list_games()
    assert "GameA (Copy)" in games
    assert "GameA (Copy) 2" in games
    assert games["GameA (Copy)"].last_played == ""
    assert games["GameA (Copy)"].path == "/games/a.exe"

    with pytest.raises(RuntimeError, match="not found"):
        GameManager.duplicate_game("DoesNotExist")


def test_export_game_strips_personal_fields_and_resolves_prefix():
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "vn-proton": {
                    "name": "vn-proton",
                    "path": "/home/user/.local/share/vn-manager/prefixes/vn-proton",
                    "runner": "/home/user/.local/share/Steam/compatibilitytools.d/GE-Proton9-20",
                    "type": "proton",
                }
            }
        ),
        encoding="utf-8",
    )
    GameManager.add_game("/games/a.exe", "GameA", "vn-proton", "v10")
    GameManager.update_game(
        "GameA",
        {
            "last_played": "2026-01-01",
            "status": "completed",
            "tags": ["Playing"],
            "developers": ["Key"],
            "cover_path": "/covers/a.png",
            "savedata_path": "/saves/a",
            "gdrive": True,
            "gamescope": {"enabled": "false", "parameters": "-w 1280"},
        },
    )

    exported = GameManager.export_game("GameA")
    assert exported["game"]["path"] == ""
    assert exported["game"]["last_played"] == ""
    assert "label" not in exported["game"]
    assert exported["game"]["status"] == "not_started"
    assert exported["game"]["tags"] == []
    assert exported["game"]["developers"] == ["Key"]
    assert exported["game"]["cover_path"] == ""
    assert exported["game"]["savedata_path"] == ""
    assert exported["game"]["gdrive"] is False
    assert exported["game"]["gamescope"]["parameters"] == ""
    assert exported["prefix"]["path"] == ""
    assert exported["prefix"]["runner"] == "GE-Proton9-20"


def test_update_prefix_references_updates_matching_games():
    GameManager.add_game("/games/a.exe", "GameA", "old-prefix", "v1")
    GameManager.add_game("/games/b.exe", "GameB", "other-prefix", "v2")

    GameManager.update_prefix_references("old-prefix", "new-prefix")
    assert GameManager.get_game("GameA").prefix == "new-prefix"
    assert GameManager.get_game("GameB").prefix == "other-prefix"


def test_cleanup_env_vars_removes_unknown_keys():
    GameManager.add_game("/games/a.exe", "GameA", "p1", "v1")
    GameManager.update_game("GameA", {"envvar": {"LANG": "ja_JP.UTF-8", "GHOST_VAR": "1"}})

    GameManager.cleanup_env_vars(["LANG", "TZ"])
    assert GameManager.get_game("GameA").envvar == {"LANG": "ja_JP.UTF-8"}


def test_corrupt_and_missing_games_json_return_empty():
    assert GameManager.list_games() == {}

    GameManager.GAME_FILE.write_text("{bad json", encoding="utf-8")
    assert GameManager.list_games() == {}
    assert GameManager.get_game("Any") is None

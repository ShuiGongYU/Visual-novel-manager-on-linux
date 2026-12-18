from core.model.game_card import (
    GameCard,
    GameScope,
    Pc98Settings,
    RtUpscaler,
    SavedataConfig,
    SavedataFileGroup,
    SavedataFolder,
)


def test_game_card_round_trip_preserves_fields():
    card = GameCard(
        name="Clannad",
        path="/games/clannad/clannad.exe",
        prefix="vn-main",
        vndb="v4",
        umu_gameid="umu-1234",
        umu_store="steam",
        ogtitle="CLANNAD",
        envvar={"LANG": "ja_JP.UTF-8"},
        dlloverride={"d3d9": "n,b"},
        gamescope=GameScope(enabled="true", parameters="-w 1920 -h 1080"),
        rtUpscaler=RtUpscaler(enabled="true", parameters="--scale 2"),
        pc98=Pc98Settings(model="VX21", ram_size="16"),
        savedata=SavedataConfig(
            mode="folders",
            folders=[SavedataFolder(path="/games/clannad/savedata", excluded=["tmp.dat"], source_id="primary")],
        ),
        gdrive=True,
    )

    serialized = card.to_dict()
    assert serialized["umu-gameid"] == "umu-1234"
    assert serialized["umu-store"] == "steam"
    assert "umu_gameid" not in serialized
    assert "umu_store" not in serialized
    assert serialized["savedata_path"] == "/games/clannad/savedata"

    restored = GameCard.from_dict("Clannad", serialized)
    assert restored.name == "Clannad"
    assert restored.umu_gameid == "umu-1234"
    assert restored.umu_store == "steam"
    assert restored.gamescope == GameScope(enabled="true", parameters="-w 1920 -h 1080")
    assert restored.rtUpscaler == RtUpscaler(enabled="true", parameters="--scale 2")
    assert restored.pc98.model == "VX21"
    assert restored.pc98.ram_size == "16"
    assert restored.savedata.folders[0].excluded == ["tmp.dat"]
    assert restored.gdrive is True


def test_game_card_from_dict_legacy_savedata_path_and_unknown_keys():
    raw = {
        "name": "IgnoredNameInPayload",
        "path": "/games/test.exe",
        "prefix": "default",
        "vndb": "v100",
        "savedata_path": "/games/save",
        "unknown_top_level": "should_be_dropped",
        "pc98": {
            "model": "PC-9821",
            "unknown_pc98_key": "drop_me",
        },
    }

    card = GameCard.from_dict("ActualName", raw)
    assert card.name == "ActualName"
    assert not hasattr(card, "unknown_top_level")
    assert card.pc98.model == "PC-9821"
    assert not hasattr(card.pc98, "unknown_pc98_key")
    assert card.savedata.mode == "folders"
    assert len(card.savedata.folders) == 1
    assert card.savedata.folders[0].path == "/games/save"
    assert card.savedata_path == "/games/save"


def test_game_card_from_dict_defaults_umu_fields_when_hyphen_keys_absent():
    raw = {
        "path": "/games/test.exe",
        "prefix": "default",
        "vndb": "v1",
        "umu_gameid": "umu-should-be-overwritten",
    }
    card = GameCard.from_dict("Test", raw)
    assert card.umu_gameid == "umu-default"
    assert card.umu_store == "none"


def test_savedata_config_invalid_mode_falls_back_to_folders():
    cfg = SavedataConfig.from_dict({"mode": "invalid-mode", "folders": [{"path": "/a"}]})
    assert cfg.mode == "folders"
    assert cfg.primary_path() == "/a"


def test_savedata_config_files_mode_primary_path():
    cfg = SavedataConfig.from_dict(
        {
            "mode": "files",
            "file_groups": [{"root": "/saves", "files": ["slot1.dat"], "source_id": "primary"}],
        }
    )
    assert cfg.mode == "files"
    assert cfg.file_groups == [SavedataFileGroup(root="/saves", files=["slot1.dat"], source_id="primary")]
    assert cfg.primary_path() == "/saves"


def test_game_card_to_dict_syncs_legacy_savedata_path_when_savedata_empty():
    card = GameCard(
        name="Legacy",
        path="/games/legacy.exe",
        prefix="default",
        vndb="v2",
        savedata_path="/games/legacy/save",
    )
    data = card.to_dict()
    assert data["savedata"]["folders"][0]["path"] == "/games/legacy/save"
    assert data["savedata_path"] == "/games/legacy/save"


def test_game_card_migrates_legacy_label_and_infers_status():
    # 旧 label 迁入 tags，有 last_played 无 status 推断为 playing；导出不再含 label
    legacy = GameCard.from_dict(
        "LegacyPlayed",
        {
            "path": "/games/a.exe",
            "prefix": "default",
            "vndb": "v1",
            "label": "  Pure  ",
            "last_played": "2026-10-01 12:00:00",
        },
    )
    assert legacy.tags == ["Pure"]
    assert legacy.status == "playing"
    serialized = legacy.to_dict()
    assert "label" not in serialized
    assert serialized["tags"] == ["Pure"]
    assert serialized["status"] == "playing"

    # 无 last_played 且无 status 推断为 not_started
    fresh = GameCard.from_dict(
        "Fresh",
        {"path": "/games/b.exe", "prefix": "default", "vndb": ""},
    )
    assert fresh.status == "not_started"
    assert fresh.tags == []
    assert fresh.developers == []

    # 已有非空 tags 时保留原 tags，不被 label 覆盖
    kept = GameCard.from_dict(
        "KeptTags",
        {
            "path": "/games/c.exe",
            "prefix": "default",
            "vndb": "",
            "label": "Old",
            "tags": ["RouteA", " ", "RouteA", "RouteB"],
            "developers": ["Key", "", "Key", "Visual Arts"],
            "status": "invalid_status",
            "last_played": "2026-10-01 12:00:00",
        },
    )
    assert kept.tags == ["RouteA", "RouteB"]
    assert kept.developers == ["Key", "Visual Arts"]
    assert kept.status == "not_started"

    for valid_status in ("not_started", "playing", "completed", "on_hold"):
        card = GameCard.from_dict(
            f"S_{valid_status}",
            {"path": "/games/d.exe", "prefix": "default", "vndb": "", "status": valid_status},
        )
        assert card.status == valid_status

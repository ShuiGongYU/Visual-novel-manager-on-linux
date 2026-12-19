import json

from core.importing.local_meta import LocalMetaStore
from core.model.game_card import GameCard


def test_game_card_new_external_ids_and_legacy_compat():
    legacy_payload = {
        "path": "/games/clannad/clannad.exe",
        "prefix": "native",
        "vndb": "v4",
    }
    legacy_card = GameCard.from_dict("CLANNAD", legacy_payload)
    assert legacy_card.vndb == "v4"
    assert legacy_card.bangumi == ""
    assert legacy_card.ymgal == ""

    card = GameCard(
        name="CLANNAD",
        path="/games/clannad/clannad.exe",
        prefix="native",
        vndb="v4",
        bangumi="13",
        ymgal="1001",
    )
    serialized = card.to_dict()
    assert serialized["bangumi"] == "13"
    assert serialized["ymgal"] == "1001"

    reloaded = GameCard.from_dict("CLANNAD", serialized)
    assert reloaded.bangumi == "13"
    assert reloaded.ymgal == "1001"


def test_local_meta_store_roundtrip_and_legacy_meta(tmp_path):
    game_dir = tmp_path / "GameA"
    game_dir.mkdir()
    (game_dir / "game.exe").write_bytes(b"exe")

    card = GameCard(
        name="GameA",
        path=str(game_dir / "game.exe"),
        prefix="native",
        vndb="v10",
        bangumi="200",
        ymgal="300",
    )
    LocalMetaStore.save(game_dir, card)
    loaded = LocalMetaStore.load(game_dir)
    assert loaded is not None
    assert loaded["vndb"] == "v10"
    assert loaded["bangumi"] == "200"
    assert loaded["ymgal"] == "300"

    # 旧版 meta.json 缺少 bangumi / ymgal 时应缺省为空串
    legacy_dir = tmp_path / "LegacyGame"
    meta_dir = legacy_dir / ".lvnm"
    meta_dir.mkdir(parents=True)
    (legacy_dir / "game.exe").write_bytes(b"exe")
    (meta_dir / "meta.json").write_text(
        json.dumps({"name": "LegacyGame", "path": "game.exe", "vndb": "v99"}),
        encoding="utf-8",
    )
    legacy_loaded = LocalMetaStore.load(legacy_dir)
    assert legacy_loaded is not None
    assert legacy_loaded["vndb"] == "v99"
    assert legacy_loaded["bangumi"] == ""
    assert legacy_loaded["ymgal"] == ""

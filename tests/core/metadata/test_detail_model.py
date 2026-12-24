import json

from core.metadata.detail import CharacterInfo, DetailImage, DetailTag, GameDetail, StaffInfo
from core.model.game_card import GameCard


def test_detail_round_trip():
    detail = GameDetail(
        descriptions={"vndb": "text"},
        ratings={"vndb": 7.7},
        tags=[DetailTag(name="School", spoiler=1)],
        characters=[CharacterInfo(name="A", image=DetailImage(url="https://x/a.jpg", sensitive=True))],
        staff=[StaffInfo(name="B", role="scenario")],
        screenshots=[DetailImage(url="https://x/s.jpg")],
    )
    assert GameDetail.from_dict(json.loads(json.dumps(detail.to_dict()))) == detail


def test_detail_tolerates_malformed_data():
    assert GameDetail.from_dict(None) == GameDetail()
    detail = GameDetail.from_dict(
        {"tags": ["bad", {"name": "ok", "extra": 1}], "characters": {}, "ratings": [], "banner": "x", "unknown": 1}
    )
    assert detail.tags == [DetailTag(name="ok")]
    assert detail.characters == []
    assert detail.ratings == {}
    assert detail.banner == DetailImage()


def test_game_card_personal_fields_are_normalized():
    base = {"path": "", "prefix": "", "vndb": ""}
    assert GameCard.from_dict("g", base).my_rating == 0
    assert GameCard.from_dict("g", {**base, "my_rating": 99}).my_rating == 10
    assert GameCard.from_dict("g", {**base, "my_rating": "bad", "comment": None}).comment == ""
    assert GameCard.from_dict("g", {**base, "private_comment": True}).private_comment is True

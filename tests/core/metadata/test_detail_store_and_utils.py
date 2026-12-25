from __future__ import annotations

import threading

import pytest

from core import config
from core.game_manager import GameManager
from core.metadata.detail import CharacterInfo, DetailImage, DetailTag, GameDetail, StaffInfo
from core.metadata.detail_store import DetailStore
from core.metadata.id_parser import (
    parse_bangumi_id,
    parse_source_id,
    parse_vndb_id,
    parse_ymgal_id,
)
from core.metadata.merger import (
    MetadataMerger,
    effective_field_priorities,
    select_display_description,
    select_display_name,
    strip_sources_from_detail,
)
from core.metadata.models import MetadataRecord
from core.metadata.rate_limiter import SlidingWindowRateLimiter
from core.metadata.tag_translation import reset_translation_cache, translate_tag


def test_detail_store_save_load_copy_delete_and_security(tmp_path):
    store = DetailStore(base_dir=tmp_path / "details")
    detail = GameDetail(
        descriptions={"vndb": "VNDB desc", "bangumi": "中文简介"},
        ratings={"vndb": 8.5, "bangumi": 8.7},
        release_date="2020-06-19",
        length=3,
        length_minutes=720,
        engine="Kirikiri",
        steam_id="1230140",
        tags=[DetailTag(name="Sci-Fi", spoiler=0, sensitive=False, category="cont", rating=2.5)],
        characters=[CharacterInfo(source="vndb", id="c1", name="ATRI", voice_actors=["Hikaru Akao"])],
        staff=[StaffInfo(source="vndb", id="s1", name="Asuta Konno", role="scenario")],
        screenshots=[DetailImage(url="https://example.com/s1.jpg", sensitive=False)],
        banner=DetailImage(url="https://example.com/banner.jpg", local_path="/tmp/b.jpg"),
    )

    did = store.save("", detail)
    assert store.is_valid_id(did)
    assert store.exists(did)

    loaded = store.load(did)
    assert loaded.descriptions == {"vndb": "VNDB desc", "bangumi": "中文简介"}
    assert loaded.engine == "Kirikiri"
    assert loaded.steam_id == "1230140"
    assert loaded.length == 3
    assert loaded.tags[0].category == "cont"
    assert loaded.characters[0].voice_actors == ["Hikaru Akao"]

    # 复制生成新 ID 且独立保存
    copied_id = store.copy(did)
    assert copied_id != did
    assert store.exists(copied_id)
    assert store.load(copied_id).steam_id == "1230140"

    # 损坏文件返回空资料
    bad_id = store.new_id()
    bad_path = store.base_dir / f"{bad_id}.json"
    bad_path.write_text("{corrupt json", encoding="utf-8")
    assert store.load(bad_id) == GameDetail()

    # 路径穿越 / 非法 ID 拒绝
    for invalid in ("../secret", "a/b", "not-a-hex-id", "A" * 32, "123"):
        assert not store.is_valid_id(invalid)
        assert not store.exists(invalid)
        assert store.load(invalid) == GameDetail()
        assert store.delete(invalid) is False
        with pytest.raises(ValueError):
            store.save(invalid, detail)

    assert store.delete(did) is True
    assert not store.exists(did)
    assert store.exists(copied_id)


def test_game_manager_detail_lifecycle(tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    assets_dir = tmp_path / "detail_cache"
    banners_dir = assets_dir / "banners"
    banners_dir.mkdir(parents=True, exist_ok=True)
    banner_file = banners_dir / "shared.jpg"
    banner_file.write_bytes(b"img")
    outside_file = tmp_path / "outside.jpg"
    outside_file.write_bytes(b"keep")

    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(config, "DETAIL_ASSETS_DIR", assets_dir)
    store = DetailStore()

    did = store.save(
        "",
        GameDetail(
            engine="BGI",
            descriptions={"vndb": "hello"},
            banner=DetailImage(url="https://example.com/b.jpg", local_path=str(banner_file)),
        ),
    )
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "MyVN", config.NATIVE_PREFIX_NAME, "v100")
    GameManager.update_game("MyVN", {"detail_id": did})

    # 改名不影响资料文件
    GameManager.update_game("MyVN", {"name": "MyVN Renamed"})
    renamed = GameManager.get_game("MyVN Renamed")
    assert renamed is not None
    assert renamed.detail_id == did
    assert store.load(renamed.detail_id).engine == "BGI"

    # 复制游戏换新 detail_id 并复制资料（共用同一横幅文件）
    assert GameManager.duplicate_game("MyVN Renamed") is True
    copied = GameManager.get_game("MyVN Renamed (Copy)")
    assert copied is not None
    assert copied.detail_id and copied.detail_id != did
    assert store.load(copied.detail_id).engine == "BGI"

    # 删除原游戏只清理原 detail 文件；共用横幅文件必须保留
    GameManager.delete_game("MyVN Renamed")
    assert not store.exists(did)
    assert store.exists(copied.detail_id)
    assert banner_file.is_file()

    # 再删除副本，横幅无人引用后应一并删除
    GameManager.delete_game("MyVN Renamed (Copy)")
    assert not store.exists(copied.detail_id)
    assert not banner_file.is_file()

    # 横幅路径位于 DETAIL_ASSETS_DIR 之外时绝不删除
    outside_id = store.save("", GameDetail(banner=DetailImage(local_path=str(outside_file))))
    GameManager.add_game(str(exe), "OutsideVN", config.NATIVE_PREFIX_NAME, "v200")
    GameManager.update_game("OutsideVN", {"detail_id": outside_id})
    GameManager.delete_game("OutsideVN")
    assert outside_file.is_file()


def test_strip_sources_from_detail():
    detail = GameDetail(
        descriptions={"vndb": "v", "bangumi": "b"},
        ratings={"vndb": 8.0, "bangumi": 9.0},
        release_date="2020-01-01",
        release_date_source="vndb",
        length=3,
        length_minutes=600,
        engine="Kirikiri",
        steam_id="123",
        tags=[DetailTag(name="Sci-Fi")],
        tags_source="vndb",
        characters=[
            CharacterInfo(source="vndb", id="1", name="VC"),
            CharacterInfo(source="bangumi", id="2", name="BC"),
        ],
        staff=[
            StaffInfo(source="vndb", id="1", name="VS"),
            StaffInfo(source="bangumi", id="2", name="BS"),
        ],
        screenshots=[DetailImage(url="https://example.com/s.jpg")],
        banner=DetailImage(url="https://example.com/b.jpg", local_path="/tmp/b.jpg"),
    )
    cleaned = strip_sources_from_detail(detail, ["vndb"])
    assert cleaned.descriptions == {"bangumi": "b"}
    assert cleaned.ratings == {"bangumi": 9.0}
    assert cleaned.release_date == ""
    assert cleaned.release_date_source == ""
    assert cleaned.length == 0
    assert cleaned.length_minutes == 0
    assert cleaned.engine == ""
    assert cleaned.steam_id == ""
    assert cleaned.tags == []
    assert cleaned.tags_source == ""
    assert [c.name for c in cleaned.characters] == ["BC"]
    assert [s.name for s in cleaned.staff] == ["BS"]
    assert cleaned.screenshots == []
    assert cleaned.banner == DetailImage()


@pytest.mark.parametrize(
    ("source", "raw", "expected"),
    [
        ("vndb", "v27448", "v27448"),
        ("vndb", "27448", "v27448"),
        ("vndb", "https://vndb.org/v27448", "v27448"),
        ("vndb", "https://vndb.org/v27448/chars#top", "v27448"),
        ("vndb", "https://example.com/v27448", ""),
        ("vndb", "v0", ""),
        ("vndb", "invalid", ""),
        ("bangumi", "297264", "297264"),
        ("bangumi", "https://bgm.tv/subject/297264", "297264"),
        ("bangumi", "https://bangumi.tv/subject/297264?foo=1", "297264"),
        ("bangumi", "https://chii.in/subject/297264", "297264"),
        ("bangumi", "https://bgm.tv/person/123", ""),
        ("bangumi", "abc", ""),
        ("ymgal", "12345", "12345"),
        ("ymgal", "GA12345", "12345"),
        ("ymgal", "https://www.ymgal.games/GA12345", "12345"),
        ("ymgal", "https://ymgal.games/game/12345", "12345"),
        ("ymgal", "https://other.site/12345", ""),
        ("unknown", "123", ""),
    ],
)
def test_id_parsers(source, raw, expected):
    assert parse_source_id(source, raw) == expected
    if source == "vndb":
        assert parse_vndb_id(raw) == expected
    elif source == "bangumi":
        assert parse_bangumi_id(raw) == expected
    elif source == "ymgal":
        assert parse_ymgal_id(raw) == expected


def test_tag_translation_lazy_and_language_gated():
    reset_translation_cache()
    assert translate_tag("Protagonist", "zh_CN") == "主人公"
    assert translate_tag("Protagonist", "zh-Hans") == "主人公"
    assert translate_tag("Protagonist", "en") == "Protagonist"
    assert translate_tag("NonExistentTagXYZ", "zh_CN") == "NonExistentTagXYZ"
    assert translate_tag("", "zh_CN") == ""


def test_rate_limiter_sliding_window_and_cancel():
    now = [0.0]
    sleeps: list[float] = []

    def _monotonic() -> float:
        return now[0]

    def _sleep(sec: float) -> None:
        sleeps.append(sec)
        now[0] += sec

    limiter = SlidingWindowRateLimiter(
        max_requests=200,
        window_seconds=300.0,
        monotonic_fn=_monotonic,
        sleep_fn=_sleep,
    )
    for _ in range(200):
        assert limiter.acquire() is True
    assert sleeps == []

    # 第 201 次请求必须等待到 300s 窗口释放
    assert limiter.acquire() is True
    assert now[0] >= 300.0 - 1e-6

    # 取消事件生效时立即返回 False
    limiter2 = SlidingWindowRateLimiter(
        max_requests=1,
        window_seconds=300.0,
        monotonic_fn=lambda: 0.0,
        sleep_fn=_sleep,
    )
    assert limiter2.acquire() is True
    cancel = threading.Event()
    cancel.set()
    assert limiter2.acquire(cancel_event=cancel) is False


def test_merger_language_priority_single_source_groups_and_preserve_on_failure():
    # 中文默认：bangumi -> ymgal -> vndb；英文默认：vndb -> bangumi -> ymgal
    zh_pri = effective_field_priorities("zh_CN", None)
    assert zh_pri["name"] == ["bangumi", "ymgal", "vndb"]
    assert zh_pri["description"] == ["bangumi", "ymgal", "vndb"]

    en_pri = effective_field_priorities("en", None)
    assert en_pri["name"] == ["vndb", "bangumi", "ymgal"]

    # 用户改过优先级时以用户设置为准
    user_pri = effective_field_priorities("zh_CN", {"description": ["vndb", "ymgal", "bangumi"]})
    assert user_pri["description"] == ["vndb", "ymgal", "bangumi"]
    assert user_pri["name"] == ["bangumi", "ymgal", "vndb"]

    detail = GameDetail(descriptions={"vndb": "EN desc", "bangumi": "中文简介", "ymgal": "月幕简介"})
    assert select_display_description(detail, "zh_CN") == "中文简介"
    assert select_display_description(detail, "en") == "EN desc"
    assert select_display_description(detail, "zh_CN", user_order=["ymgal", "vndb", "bangumi"]) == "月幕简介"
    # Bangumi 简介为日文原文时改用中文来源，用户自定义顺序仍优先
    ja_detail = GameDetail(descriptions={"bangumi": "地表の多くが海に沈んだ近未来。", "ymgal": "アトリ沉睡在不远的未来的海底仓库之中。"})
    assert select_display_description(ja_detail, "zh_CN", user_order=zh_pri["description"]).startswith("アトリ沉睡")
    assert select_display_description(ja_detail, "zh_CN", user_order=["bangumi", "vndb", "ymgal"]).startswith("地表")
    assert select_display_description(GameDetail(descriptions={"bangumi": "海に沈んだ"}), "zh_CN") == "海に沈んだ"
    assert select_display_name({"vndb": "ATRI", "bangumi": "亚托莉"}, "zh_CN") == "亚托莉"
    assert select_display_name({"vndb": "ATRI", "bangumi": "亚托莉"}, "en") == "ATRI"

    vndb_rec = MetadataRecord(
        source="vndb",
        id="v27448",
        title="ATRI",
        description="VNDB desc",
        rating=8.2,
        detail=GameDetail(
            descriptions={"vndb": "VNDB desc"},
            ratings={"vndb": 8.2},
            characters=[CharacterInfo(source="vndb", id="c1", name="VNDB Char")],
            staff=[StaffInfo(source="vndb", id="s1", name="VNDB Staff")],
            steam_id="1230140",
            engine="Kirikiri",
        ),
    )
    bgm_rec = MetadataRecord(
        source="bangumi",
        id="297264",
        title="Completely Different Title",
        description="BGM desc",
        rating=8.6,
        detail=GameDetail(
            descriptions={"bangumi": "BGM desc"},
            ratings={"bangumi": 8.6},
            characters=[CharacterInfo(source="bangumi", id="bc1", name="BGM Char")],
            staff=[StaffInfo(source="bangumi", id="bs1", name="BGM Staff")],
        ),
    )

    existing = GameDetail(
        descriptions={"ymgal": "Old Ymgal Desc"},
        ratings={"ymgal": 9.0},
    )

    # skip_similarity_filter=True 时保留差异大的 Bangumi 源
    merged = MetadataMerger.merge(
        {"vndb": vndb_rec, "bangumi": bgm_rec},
        skip_similarity_filter=True,
        existing_detail=existing,
        language="zh_CN",
    )
    assert merged is not None
    assert merged.detail is not None
    # descriptions / ratings 保留全部成功源和旧的未请求源
    assert merged.detail.descriptions == {
        "ymgal": "Old Ymgal Desc",
        "vndb": "VNDB desc",
        "bangumi": "BGM desc",
    }
    assert merged.detail.ratings == {"ymgal": 9.0, "vndb": 8.2, "bangumi": 8.6}
    # 角色和制作人员整组取自一个源（中文优先 bangumi），不跨源合并
    assert [c.name for c in merged.detail.characters] == ["BGM Char"]
    assert [s.name for s in merged.detail.staff] == ["BGM Staff"]
    assert merged.detail.steam_id == "1230140"
    assert merged.detail.engine == "Kirikiri"


def test_detail_store_load_titles_follows_file_updates(tmp_path):
    store = DetailStore(tmp_path)
    detail_id = store.save("", GameDetail(source_values={"cn_title": {"vndb": "旧"}, "developers": {"vndb": ["Key"]}}))
    assert store.load_titles(detail_id).source_values == {"cn_title": {"vndb": "旧"}}

    store.save(detail_id, GameDetail(source_values={"cn_title": {"vndb": "新标题"}}))
    assert store.load_titles(detail_id).source_values == {"cn_title": {"vndb": "新标题"}}

    (tmp_path / f"{detail_id}.json").write_text("{broken", encoding="utf-8")
    assert store.load_titles(detail_id).source_values == {}
    assert store.load_titles("").source_values == {}
    assert store.load_titles("../x").source_values == {}

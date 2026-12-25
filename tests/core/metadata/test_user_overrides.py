from __future__ import annotations

from pathlib import Path

import pytest

from core import config
from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.metadata.auto_match import TitleSearchError, TitleSearchResult
from core.metadata.detail import DetailImage, DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.merger import merge_details, strip_sources_from_detail
from core.metadata.models import MetadataRecord
from core.metadata.providers.bangumi import BangumiProvider, clean_bangumi_query
from core.metadata.user_overrides import (
    LOCKABLE_FIELDS,
    SELECTABLE_SOURCE_FIELDS,
    available_sources_for_field,
    has_effective_detail,
    is_valid_release_date,
    normalize_lock_value,
    resolve_effective_banner_path,
    resolve_effective_description,
    resolve_effective_developers,
    resolve_effective_engine,
    resolve_effective_length_minutes,
    resolve_effective_original_title,
    resolve_effective_release_date,
    resolve_effective_tags,
)
from core.model.game_card import GameCard


def test_game_card_lock_fields_validation_and_legacy_defaults():
    # 旧数据缺省为空
    legacy = GameCard.from_dict("OldVN", {"path": "/a.exe", "prefix": "p", "vndb": "v1"})
    assert legacy.meta_locks == {}
    assert legacy.meta_field_sources == {}
    assert legacy.meta_locked_sources == []

    # 非法字段、非法类型、非法来源全部清洗丢弃
    dirty = GameCard.from_dict(
        "DirtyVN",
        {
            "path": "/a.exe",
            "prefix": "p",
            "vndb": "v1",
            "meta_locks": {
                "original_title": "手改原名",
                "developers": "Key, Visual Arts， Key",
                "tags": ["Sci-Fi", "  ", "Sci-Fi", "Drama"],
                "length_minutes": 120,
                "release_date": "2020-02-29",
                "bad_field": "ignored",
                "engine": 123,
            },
            "meta_field_sources": {
                "description": "bangumi",
                "cover": "vndb",
                "engine": "vndb",  # 不允许选源
                "tags": "unknown",  # 不支持的来源
            },
            "meta_locked_sources": ["vndb", "invalid", "VNDB", "ymgal"],
        },
    )
    assert dirty.meta_locks == {
        "original_title": "手改原名",
        "developers": ["Key", "Visual Arts"],
        "tags": ["Sci-Fi", "Drama"],
        "length_minutes": 120,
        "release_date": "2020-02-29",
    }
    assert dirty.meta_field_sources == {"description": "bangumi", "cover": "vndb"}
    assert dirty.meta_locked_sources == ["vndb", "ymgal"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", True),
        ("2020", True),
        ("2020-06", True),
        ("2020-06-19", True),
        ("2020-02-29", True),
        ("2021-02-29", False),
        ("2020-13-01", False),
        ("2020-00-10", False),
        ("20-06-19", False),
        ("not-a-date", False),
    ],
)
def test_release_date_validation(raw, expected):
    assert is_valid_release_date(raw) is expected


def test_normalize_lock_value_edge_cases():
    assert "length_minutes" in LOCKABLE_FIELDS
    assert "engine" not in SELECTABLE_SOURCE_FIELDS
    assert normalize_lock_value("length_minutes", -5) == (False, None)
    assert normalize_lock_value("length_minutes", True) == (False, None)
    assert normalize_lock_value("length_minutes", 0) == (True, 0)
    assert normalize_lock_value("release_date", "") == (True, "")
    assert normalize_lock_value("release_date", "2023-02-30") == (False, None)
    assert normalize_lock_value("original_title", "") == (True, "")
    assert normalize_lock_value("unknown", "x") == (False, None)


def test_source_values_merge_roundtrip_and_strip():
    vndb_rec = MetadataRecord(
        source="vndb",
        id="v1",
        original_title="アトリ",
        developers=["Frontwing"],
        release_date="2020-06-19",
        cover_url="https://vndb/cover.jpg",
        detail=GameDetail(
            descriptions={"vndb": "EN desc"},
            tags=[DetailTag(name="SpoilerTag", spoiler=2, sensitive=True, category="ero", rating=2.5)],
            release_date="2020-06-19",
            release_date_source="vndb",
            tags_source="vndb",
        ),
    )
    bgm_rec = MetadataRecord(
        source="bangumi",
        id="2",
        original_title="ATRI BGM",
        developers=["ANIPLEX.EXE"],
        release_date="2020-06-18",
        cover_url="https://bgm/cover.jpg",
        detail=GameDetail(
            descriptions={"bangumi": "中文简介"},
            tags=[DetailTag(name="Galgame", spoiler=0, sensitive=False)],
            release_date="2020-06-18",
            release_date_source="bangumi",
            tags_source="bangumi",
        ),
    )

    merged = merge_details(
        {"vndb": vndb_rec, "bangumi": bgm_rec},
        priorities={
            "name": ["vndb", "bangumi", "ymgal"],
            "description": ["bangumi", "ymgal", "vndb"],
            "cover": ["vndb", "bangumi", "ymgal"],
            "rating": ["vndb", "bangumi", "ymgal"],
            "release_date": ["vndb", "bangumi", "ymgal"],
            "developers": ["vndb", "bangumi", "ymgal"],
            "tags": ["vndb", "bangumi", "ymgal"],
        },
    )

    # 往返序列化后 source_values["tags"] 仍为 DetailTag 实例
    restored = GameDetail.from_dict(merged.to_dict())
    assert available_sources_for_field(restored, "original_title") == ["vndb", "bangumi"]
    assert available_sources_for_field(restored, "description") == ["vndb", "bangumi"]
    assert isinstance(restored.source_values["tags"]["vndb"][0], DetailTag)
    assert restored.source_values["tags"]["vndb"][0].spoiler == 2

    # 剔除 vndb 后 bangumi 仍保留
    stripped = strip_sources_from_detail(restored, ["vndb"])
    assert available_sources_for_field(stripped, "original_title") == ["bangumi"]
    assert "vndb" not in stripped.descriptions
    assert "vndb" not in stripped.source_values.get("cover", {})


def test_user_overrides_resolution_priority_and_tag_attributes():
    detail = GameDetail(
        descriptions={"vndb": "EN desc", "bangumi": "中文简介"},
        source_values={
            "original_title": {"vndb": "VNDB Title", "bangumi": "BGM Title"},
            "developers": {"vndb": ["VNDB Dev"], "bangumi": ["BGM Dev"]},
            "release_date": {"vndb": "2020-06-19", "bangumi": "2020-06-18"},
            "tags": {
                "vndb": [
                    DetailTag(name="Twist", spoiler=2, sensitive=True, category="ero", rating=3.0),
                    DetailTag(name="Sci-Fi", spoiler=0, sensitive=False, category="cont", rating=2.0),
                ]
            },
        },
        length_minutes=700,
        engine="Kirikiri",
        banner=DetailImage(local_path="/cache/auto_banner.jpg"),
    )
    card = GameCard(
        name="ATRI",
        path="/g.exe",
        prefix="p",
        vndb="v27448",
        tags=["用户自定义标签"],
        meta_field_sources={
            "original_title": "bangumi",
            "developers": "bangumi",
            "release_date": "ymgal",  # 该源暂无数据，应回落自动
        },
        meta_locks={
            "description": "手写简介",
            "tags": ["Twist", "CustomNew"],
            "engine": "CustomEngine",
            "length_minutes": 120,
            "banner": "/local/my_banner.png",
        },
    )

    assert resolve_effective_original_title(card, detail, ["vndb", "bangumi"]) == "BGM Title"
    assert resolve_effective_developers(card, detail, ["vndb", "bangumi"]) == ["BGM Dev"]
    assert resolve_effective_release_date(card, detail) == "2020-06-19"
    assert resolve_effective_description(card, detail, "zh_CN") == "手写简介"
    assert resolve_effective_engine(card, detail) == "CustomEngine"
    assert resolve_effective_length_minutes(card, detail) == 120
    assert resolve_effective_banner_path(card, detail) == "/local/my_banner.png"

    eff_tags = resolve_effective_tags(card, detail)
    assert [(t.name, t.spoiler, t.sensitive) for t in eff_tags] == [
        ("Twist", 2, True),
        ("CustomNew", 0, False),
    ]
    # 用户自己的 GameCard.tags 绝不能被改动
    assert card.tags == ["用户自定义标签"]

    # 仅有锁定值时也视为已有详情内容
    empty_detail = GameDetail()
    assert has_effective_detail(card, empty_detail) is True
    assert has_effective_detail(GameCard(name="X", path="/x", prefix="p", vndb=""), empty_detail) is False


def test_bangumi_query_cleaning_and_retry(monkeypatch):
    assert clean_bangumi_query("ATRI -My Dear Moments-") == "ATRI My Dear Moments"
    assert clean_bangumi_query("まいてつ Last Run!!") == "まいてつ Last Run"
    assert clean_bangumi_query("サマーポケッツー") == "サマーポケッツー"  # 保留长音符 ー
    assert clean_bangumi_query("!!!") == "!!!"

    called_urls: list[str] = []

    class _Resp:
        def __init__(self, items, status_code=200):
            self._items = items
            self.status_code = status_code

        def raise_for_status(self):
            pass

        def json(self):
            return {"list": self._items}

    def _fake_get(url, params=None, headers=None, timeout=10.0):
        called_urls.append(url)
        # 第一次（清洗后）返回空，第二次（原标题）命中
        if len(called_urls) == 1:
            return _Resp([])
        return _Resp([{"id": 123, "name": "Foo!", "name_cn": "Foo!"}])

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", _fake_get)
    provider = BangumiProvider()
    hits = provider.search("Foo!")
    assert len(called_urls) == 2
    assert len(hits) == 1
    assert hits[0].id == "123"

    # search_subject_titles 同样清洗后空结果重试原标题
    called_urls.clear()
    res = provider.search_subject_titles("Foo!")
    assert len(called_urls) == 2
    assert res.error == TitleSearchError.NONE
    assert res.results[0]["id"] == "123"


def test_local_meta_roundtrip_locks_and_untrusted_paths(tmp_path):
    game_dir = tmp_path / "Game"
    game_dir.mkdir(parents=True)
    exe = game_dir / "game.exe"
    exe.write_bytes(b"exe")
    cover = tmp_path / "cover.png"
    cover.write_bytes(b"img")
    banner = tmp_path / "banner.png"
    banner.write_bytes(b"bnr")

    card = GameCard(
        name="Game",
        path=str(exe),
        prefix="p",
        vndb="v1",
        cover_path=str(cover),
        meta_locks={
            "original_title": "Locked Title",
            "cover": str(cover),
            "banner": str(banner),
        },
        meta_field_sources={"description": "bangumi"},
        meta_locked_sources=["vndb"],
    )
    LocalMetaStore.save(game_dir, card)
    loaded = LocalMetaStore.load(game_dir)
    assert loaded is not None
    assert loaded["meta_locks"]["original_title"] == "Locked Title"
    assert "banner" not in loaded["meta_locks"]
    # cover 锁指向导入后的本地封面路径，而非原始绝对路径
    assert Path(loaded["meta_locks"]["cover"]).parent == (game_dir / ".vnmanager").resolve()
    assert loaded["meta_field_sources"] == {"description": "bangumi"}
    assert loaded["meta_locked_sources"] == ["vndb"]


def test_cleanup_banner_respects_banner_lock_and_cache_boundary(tmp_path, monkeypatch):
    details_dir = tmp_path / "details"
    assets_dir = tmp_path / "detail_cache"
    banners_dir = assets_dir / "banners"
    banners_dir.mkdir(parents=True)
    cached_banner = banners_dir / "cached.jpg"
    cached_banner.write_bytes(b"img")
    user_banner = tmp_path / "user_banner.jpg"
    user_banner.write_bytes(b"user")

    monkeypatch.setattr(config, "DETAILS_DIR", details_dir)
    monkeypatch.setattr(config, "DETAIL_ASSETS_DIR", assets_dir)

    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "Locker", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("Locker", {"meta_locks": {"banner": str(cached_banner)}})

    # 被另一游戏的 banner 锁引用时不能删
    GameManager.cleanup_banner(str(cached_banner))
    assert cached_banner.is_file()

    # 用户本地文件位于 DETAIL_ASSETS_DIR 外，绝不删除
    GameManager.cleanup_banner(str(user_banner))
    assert user_banner.is_file()


def test_auto_values_keep_merged_choice_instead_of_name_priority():
    detail = GameDetail(
        release_date="2020-06-19",
        tags=[DetailTag(name="Robot")],
        source_values={
            "release_date": {"vndb": "2020-06-19", "bangumi": "2020-06-20"},
            "tags": {"vndb": [DetailTag(name="Robot")], "bangumi": [DetailTag(name="机器人")]},
        },
    )
    card = GameCard(name="G", path="/g", prefix="", vndb="")
    assert resolve_effective_release_date(card, detail) == "2020-06-19"
    assert [t.name for t in resolve_effective_tags(card, detail)] == ["Robot"]

    card.meta_field_sources = {"release_date": "bangumi", "tags": "bangumi"}
    assert resolve_effective_release_date(card, detail) == "2020-06-20"
    assert [t.name for t in resolve_effective_tags(card, detail)] == ["机器人"]


def test_resolve_display_title_languages_and_fallbacks():
    from core.metadata.user_overrides import effective_title_language, resolve_display_title

    assert effective_title_language("follow_app", "zh_CN") == "zh"
    assert effective_title_language("follow_app", "en_US") == "en"
    assert effective_title_language("ja", "zh_CN") == "ja"
    assert effective_title_language("invalid", "zh_CN") == "zh"

    detail = GameDetail(
        source_values={
            "original_title": {"vndb": "サマポケ", "bangumi": "Summer Pockets JP"},
            "cn_title": {"vndb": "夏日口袋(V)", "bangumi": "夏日口袋(B)"},
            "en_title": {"vndb": "Summer Pockets EN"},
            "latin_title": {"vndb": "Summer Pockets Latin"},
        }
    )
    card = GameCard(
        name="SummerPockets",
        path="/games/SummerPockets/SummerPockets.exe",
        prefix="p",
        vndb="v20424",
    )

    assert resolve_display_title(card, detail, title_language="zh", app_language="zh_CN", name_order=("bangumi", "vndb")) == "夏日口袋(B)"
    assert resolve_display_title(card, detail, title_language="zh", app_language="zh_CN", name_order=("vndb", "bangumi")) == "夏日口袋(V)"
    assert resolve_display_title(card, detail, title_language="ja", app_language="en", name_order=("vndb", "bangumi")) == "サマポケ"
    assert resolve_display_title(card, detail, title_language="en", app_language="zh_CN", name_order=("vndb", "bangumi")) == "Summer Pockets EN"
    assert resolve_display_title(card, detail, title_language="follow_app", app_language="zh_CN", name_order=("bangumi", "vndb")) == "夏日口袋(B)"
    assert resolve_display_title(card, detail, title_language="follow_app", app_language="en_US", name_order=("vndb", "bangumi")) == "Summer Pockets EN"

    # 锁定原名时日文原名模式使用锁定值
    card.meta_locks = {"original_title": "Custom JP"}
    assert resolve_display_title(card, detail, title_language="ja", name_order=("vndb",)) == "Custom JP"

    # 英文缺失时回退罗马字 -> 原名 -> 条目名
    no_en = GameDetail(
        source_values={
            "original_title": {"vndb": "原名"},
            "latin_title": {"vndb": "Romaji"},
        }
    )
    assert resolve_display_title(card, no_en, title_language="en", name_order=("vndb",)) == "Romaji"

    no_latin = GameDetail(source_values={"original_title": {"vndb": "原名"}})
    card_unlocked = GameCard(
        name="SummerPockets",
        path="/games/SummerPockets/game.exe",
        prefix="p",
        vndb="v20424",
    )
    assert resolve_display_title(card_unlocked, no_latin, title_language="en", name_order=("vndb",)) == "原名"
    assert resolve_display_title(card_unlocked, GameDetail(), title_language="zh", name_order=("vndb",)) == "SummerPockets"


def test_manual_name_flag_and_path_inference():
    from core.metadata.user_overrides import (
        format_display_subtitle,
        is_auto_named_by_path,
        is_manual_name,
        resolve_display_title,
    )

    assert is_auto_named_by_path("clannad", "/games/[Key] CLANNAD ver 1.2/game.exe") is True
    assert is_auto_named_by_path("game", "/games/folder/GAME.exe") is True
    assert is_auto_named_by_path("My Custom Name", "/games/folder/game.exe") is False

    # 旧数据无 manual_name 时反序列化为 None，按路径推断
    legacy_auto = GameCard.from_dict(
        "CLANNAD", {"path": "/games/[Key] CLANNAD/game.exe", "prefix": "p", "vndb": "v4"}
    )
    assert legacy_auto.manual_name is None
    assert is_manual_name(legacy_auto) is False

    legacy_manual = GameCard.from_dict(
        "我的最爱", {"path": "/games/some_dir/run.exe", "prefix": "p", "vndb": "v4"}
    )
    assert legacy_manual.manual_name is None
    assert is_manual_name(legacy_manual) is True

    detail = GameDetail(source_values={"cn_title": {"vndb": "团子大家族"}})
    assert resolve_display_title(legacy_manual, detail, title_language="zh") == "我的最爱"
    assert resolve_display_title(legacy_auto, detail, title_language="zh") == "团子大家族"

    # 显式标记优先级高于路径推断
    explicit_manual = GameCard(
        name="game", path="/games/game/game.exe", prefix="p", vndb="v1", manual_name=True
    )
    assert is_manual_name(explicit_manual) is True
    assert resolve_display_title(explicit_manual, detail, title_language="zh") == "game"

    assert format_display_subtitle(["Key", "VisualArts"], "wine-p") == "Key, VisualArts"
    assert format_display_subtitle([], "wine-p") == "wine-p"

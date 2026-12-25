from core.metadata.matching import max_title_similarity, title_similarity
from core.metadata.merger import MetadataMerger
from core.metadata.models import MetadataRecord


def test_matching_similarity_uses_max_candidate_title():
    assert title_similarity("CLANNAD", "clannad") == 1.0
    assert title_similarity("CLANNAD", "") == 0.0
    score = max_title_similarity(
        ["CLANNAD", "クラナド"],
        ["团子大家族", "クラナド"],
    )
    assert score == 1.0


def test_merger_drops_mismatched_source_and_merges_by_field_priority():
    records = {
        "vndb": MetadataRecord(
            source="vndb",
            id="v4",
            title="CLANNAD",
            original_title="クラナド",
            description="English desc",
            release_date="2004-04-28",
            rating=8.8,
            developers=["Key"],
            tags=["Drama"],
            cover_url="https://vndb/cover.jpg",
        ),
        "bangumi": MetadataRecord(
            source="bangumi",
            id="13",
            title="团子大家族",
            original_title="CLANNAD",
            cn_title="团子大家族",
            description="中文简介",
            release_date="2004-04-28",
            rating=9.2,
            developers=["Key"],
            tags=["催泪"],
            cover_url="https://bgm/cover.jpg",
        ),
        "ymgal": MetadataRecord(
            source="ymgal",
            id="999",
            title="完全无关的游戏",
            original_title="Unrelated Game",
            description="Wrong game",
            cover_url="https://ymgal/wrong.jpg",
        ),
    }

    merged = MetadataMerger.merge(
        records,
        field_priorities={
            "name": ["bangumi", "vndb", "ymgal"],
            "description": ["bangumi", "vndb", "ymgal"],
            "cover": ["vndb", "bangumi", "ymgal"],
            "rating": ["bangumi", "vndb", "ymgal"],
            "release_date": ["vndb", "bangumi", "ymgal"],
            "developers": ["vndb", "bangumi", "ymgal"],
            "tags": ["bangumi", "vndb", "ymgal"],
        },
    )

    assert merged is not None
    assert merged.title == "团子大家族"
    assert merged.description == "中文简介"
    assert merged.cover_url == "https://vndb/cover.jpg"
    assert merged.alternate_cover_urls == ["https://bgm/cover.jpg"]
    assert merged.rating == 9.2
    assert merged.tags == ["催泪"]
    # ymgal 与主结果不是同一游戏，应被剔除
    assert merged.source_ids == {"vndb": "v4", "bangumi": "13"}


def test_merger_all_disagree_keeps_only_highest_priority_source():
    records = {
        "vndb": MetadataRecord(source="vndb", id="v1", title="Alpha Game"),
        "bangumi": MetadataRecord(source="bangumi", id="2", title="Beta Novel"),
        "ymgal": MetadataRecord(source="ymgal", id="3", title="Gamma Story"),
    }

    merged = MetadataMerger.merge(records, primary_order=["bangumi", "vndb", "ymgal"])
    assert merged is not None
    assert merged.source == "bangumi"
    assert merged.id == "2"
    assert merged.title == "Beta Novel"
    assert merged.source_ids == {"bangumi": "2"}


def test_title_source_values_merge_strip_and_legacy_compat():
    from core.metadata.detail import GameDetail
    from core.metadata.merger import merge_details, strip_sources_from_detail
    from core.metadata.providers.vndb import _extract_titles

    main_t, orig_t, cn_t, en_t = _extract_titles(
        {
            "title": "Summer Pockets",
            "titles": [
                {"lang": "ja", "title": "サマーポケッツ"},
                {"lang": "zh-Hans", "title": "夏日口袋"},
                {"lang": "en", "title": "Summer Pockets EN"},
            ],
        }
    )
    assert (main_t, orig_t, cn_t, en_t) == (
        "Summer Pockets",
        "サマーポケッツ",
        "夏日口袋",
        "Summer Pockets EN",
    )

    vndb_rec = MetadataRecord(
        source="vndb",
        id="v20424",
        title="Summer Pockets",
        original_title="サマーポケッツ",
        cn_title="夏日口袋",
        en_title="Summer Pockets EN",
        latin_title="Summer Pockets",
    )
    bgm_rec = MetadataRecord(
        source="bangumi",
        id="202270",
        title="夏日口袋",
        original_title="サマーポケッツ",
        cn_title="夏日口袋",
    )
    ymgal_rec = MetadataRecord(
        source="ymgal",
        id="34452",
        title="夏日口袋Y",
        original_title="サマーポケッツ",
        cn_title="夏日口袋Y",
    )
    merged = merge_details(
        {"vndb": vndb_rec, "bangumi": bgm_rec, "ymgal": ymgal_rec},
        priorities={
            "name": ["vndb", "bangumi", "ymgal"],
            "description": ["vndb", "bangumi", "ymgal"],
            "cover": ["vndb", "bangumi", "ymgal"],
            "rating": ["vndb", "bangumi", "ymgal"],
            "release_date": ["vndb", "bangumi", "ymgal"],
            "developers": ["vndb", "bangumi", "ymgal"],
            "tags": ["vndb", "bangumi", "ymgal"],
        },
    )
    assert merged.source_values["cn_title"] == {
        "vndb": "夏日口袋",
        "bangumi": "夏日口袋",
        "ymgal": "夏日口袋Y",
    }
    # Bangumi / Ymgal 的 title 不得写入 en_title 或 latin_title
    assert merged.source_values["en_title"] == {"vndb": "Summer Pockets EN"}
    assert merged.source_values["latin_title"] == {"vndb": "Summer Pockets"}

    stripped = strip_sources_from_detail(merged, ["vndb"])
    assert "en_title" not in stripped.source_values
    assert "latin_title" not in stripped.source_values
    assert stripped.source_values["cn_title"] == {"bangumi": "夏日口袋", "ymgal": "夏日口袋Y"}

    # 旧详情文件（不含新键）兼容读取
    legacy = GameDetail.from_dict({"source_values": {"original_title": {"vndb": "サマーポケッツ"}}})
    assert legacy.source_values == {"original_title": {"vndb": "サマーポケッツ"}}

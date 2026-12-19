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

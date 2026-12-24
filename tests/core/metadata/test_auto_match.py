import requests

from core.metadata.auto_match import (
    AUTO_MATCH_MARGIN,
    AUTO_MATCH_THRESHOLD,
    TitleSearchError,
    pick_confident_match,
)
from core.metadata.matching import title_similarity
from core.metadata.providers.bangumi import BangumiProvider


def test_pick_confident_match_exact_and_aliases():
    results = [
        {
            "id": "v100",
            "title": "Some Romaji Title",
            "alttitle": "原名タイトル",
            "titles": [
                {"title": "中文别名"},
                {"title": "Romaji Alias", "latin": "Latin Title"},
            ],
        },
        {
            "id": "v200",
            "title": "Another Game",
            "alttitle": "別のゲーム",
            "titles": [],
        },
    ]

    # 命中原名 alttitle
    res_alt = pick_confident_match("原名タイトル", results)
    assert res_alt.vndb_id == "v100"
    assert res_alt.score == 1.0
    assert res_alt.reason == "matched"

    # 命中别名 titles[].title
    res_alias = pick_confident_match("中文别名", results)
    assert res_alias.vndb_id == "v100"
    assert res_alias.score == 1.0

    # 命中罗马字 title / latin
    res_latin = pick_confident_match("Latin Title", results)
    assert res_latin.vndb_id == "v100"
    assert res_latin.score == 1.0


def test_pick_confident_match_threshold_boundary():
    # 构造长度 25 的字符串，修改 2 个字符：ratio = 46 / 50 = 0.92
    base = "abcdefghijklmnopqrstuvwxy"
    near = "abcdefghijklmnopqrstuvwxz"  # 48/50 = 0.96
    exact_092 = "abcdefghijklmnopqrstuvwzz"  # 46/50 = 0.92
    below_092 = "abcdefghijklmnopqrstuvzzz"  # 44/50 = 0.88

    assert AUTO_MATCH_THRESHOLD == 0.92
    assert title_similarity(base, exact_092) == 0.92
    assert title_similarity(base, below_092) < 0.92

    pass_res = pick_confident_match(base, [{"id": "v1", "title": exact_092}])
    assert pass_res.vndb_id == "v1"
    assert pass_res.score == 0.92

    fail_res = pick_confident_match(base, [{"id": "v1", "title": below_092}])
    assert fail_res.vndb_id is None
    assert fail_res.reason == "below_threshold"

    # 0.96 只有一个候选时也通过
    single_ok = pick_confident_match(base, [{"id": "v1", "title": near}])
    assert single_ok.vndb_id == "v1"


def test_pick_confident_match_margin_boundary():
    assert AUTO_MATCH_MARGIN == 0.05
    # 长度 20 的字符串：
    # 1 处不同 -> 38/40 = 0.95
    # 2 处不同 -> 36/40 = 0.90 (差值 0.05 -> 应通过)
    # 1 处不同 vs 1 处不同 -> 差值 0.00 -> 应拒绝
    query = "abcdefghijklmnopqrst"
    cand_095 = "abcdefghijklmnopqrsz"
    cand_090 = "abcdefghijklmnopqrzz"

    assert title_similarity(query, cand_095) == 0.95
    assert title_similarity(query, cand_090) == 0.90

    # 领先刚好 0.05 -> 通过
    ok_res = pick_confident_match(
        query,
        [
            {"id": "v1", "title": cand_095},
            {"id": "v2", "title": cand_090},
        ],
    )
    assert ok_res.vndb_id == "v1"
    assert ok_res.reason == "matched"

    # 领先不足 0.05 -> 拒绝
    ambiguous_res = pick_confident_match(
        query,
        [
            {"id": "v1", "title": cand_095},
            {"id": "v2", "title": cand_095},
        ],
    )
    assert ambiguous_res.vndb_id is None
    assert ambiguous_res.reason == "ambiguous_margin"


def test_pick_confident_match_empty_inputs():
    assert pick_confident_match("", [{"id": "v1", "title": "Test"}]).vndb_id is None
    assert pick_confident_match("Test", []).vndb_id is None
    assert pick_confident_match("Test", [{"title": "Test"}]).vndb_id is None


def test_pick_confident_match_bangumi_entries():
    results = [
        {"id": "13", "name": "CLANNAD", "name_cn": "团子大家族"},
        {"id": "99", "name": "Air", "name_cn": "青空"},
    ]
    res_cn = pick_confident_match("团子大家族", results)
    assert res_cn.matched_id == "13"
    assert res_cn.score == 1.0

    res_orig = pick_confident_match("CLANNAD", results)
    assert res_orig.matched_id == "13"


def test_bangumi_search_subject_titles_and_errors(monkeypatch):
    class _FakeResp:
        def __init__(self, payload, status_code=200):
            self._payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                err = requests.HTTPError(f"HTTP {self.status_code}")
                err.response = self
                raise err

        def json(self):
            return self._payload

    captured = {}

    def _ok_get(url, params=None, headers=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["headers"] = headers
        captured["timeout"] = timeout
        return _FakeResp(
            {
                "list": [
                    {
                        "id": 13,
                        "name": "CLANNAD",
                        "name_cn": "团子大家族",
                        "images": {"large": "https://example.com/cover.jpg"},
                    }
                ]
            }
        )

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", _ok_get)
    provider = BangumiProvider(token="tok-1", timeout=10.0)
    ok = provider.search_subject_titles("CLANNAD")
    assert ok.error == TitleSearchError.NONE
    assert ok.results == [{"id": "13", "name": "CLANNAD", "name_cn": "团子大家族"}]
    assert captured["timeout"] == 5.0
    assert captured["headers"]["Authorization"] == "Bearer tok-1"
    assert captured["params"]["responseGroup"] == "small"

    # 空查询
    assert provider.search_subject_titles("  ").error == TitleSearchError.EMPTY

    # 429 限流
    monkeypatch.setattr(
        "core.metadata.providers.bangumi.requests.get",
        lambda *_a, **_kw: _FakeResp({}, status_code=429),
    )
    assert provider.search_subject_titles("CLANNAD").error == TitleSearchError.RATE_LIMITED

    # 网络超时
    def _timeout_get(*_a, **_kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", _timeout_get)
    assert provider.search_subject_titles("CLANNAD").error == TitleSearchError.NETWORK


def test_title_similarity_unifies_separators_and_width():
    assert title_similarity("NUKITASHI_2", "NUKITASHI 2") == 1.0
    assert title_similarity("常轨脱离Creative Re：Re：call", "常轨脱离Creative Re:Re:call") == 1.0
    assert title_similarity("秋之回忆~从今以后~again", "秋之回忆：从今以后～AGAIN") == 1.0
    # 区分作品的符号不得抹平
    assert title_similarity("eden*", "eden") < 1.0
    assert title_similarity("水夏 A.S.+", "水夏 A.S.") < 1.0


def test_pick_confident_match_unique_exact_ignores_margin():
    base = {"id": "1", "name": "ハミダシクリエイティブ"}
    sequel = {"id": "2", "name": "ハミダシクリエイティブ凸"}
    assert pick_confident_match("ハミダシクリエイティブ", [sequel, base]).matched_id == "1"

    # 多个条目完全同名时仍留空
    duplicated = pick_confident_match("ハミダシクリエイティブ", [base, sequel, {**base, "id": "3"}])
    assert duplicated.matched_id is None
    assert duplicated.reason == "ambiguous_margin"

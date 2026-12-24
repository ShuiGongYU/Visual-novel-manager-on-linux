import pytest
import requests

from core.metadata.providers import bangumi
from core.metadata.providers.bangumi import BANGUMI_USER_AGENT, BangumiProvider
from core.metadata.providers.vndb import VndbProvider
from core.metadata.providers.ymgal import (
    YMGAL_CLIENT_ID,
    YMGAL_CLIENT_SECRET,
    YmgalProvider,
)


class _DummyResponse:
    def __init__(self, json_data=None, status_code=200):
        self._json_data = json_data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"HTTP {self.status_code}")
            err.response = self
            raise err

    def json(self):
        return self._json_data


def test_vndb_provider_search_and_fetch(monkeypatch):
    def fake_post(url, json=None, timeout=None):
        filters = json["filters"]
        if filters[0] == "search":
            return _DummyResponse(
                {
                    "results": [
                        {
                            "id": "v4",
                            "title": "CLANNAD",
                            "titles": [
                                {"lang": "ja", "title": "クラナド"},
                                {"lang": "zh-Hans", "title": "团子大家族"},
                            ],
                            "image": {"url": "https://t.vndb.org/cv/4.jpg"},
                        }
                    ]
                }
            )
        return _DummyResponse(
            {
                "results": [
                    {
                        "id": "v4",
                        "title": "CLANNAD",
                        "titles": [{"lang": "ja", "title": "クラナド"}],
                        "released": "2004-04-28",
                        "rating": 88,
                        "description": "A story about family.",
                        "image": {"url": "https://t.vndb.org/cv/4.jpg"},
                        "developers": [{"name": "Key"}],
                        "tags": [{"name": "Drama"}, {"name": "Romance"}],
                    }
                ]
            }
        )

    monkeypatch.setattr("core.metadata.providers.vndb.requests.post", fake_post)
    provider = VndbProvider()

    hits = provider.search("CLANNAD")
    assert len(hits) == 1
    assert hits[0].id == "v4"
    assert hits[0].original_title == "クラナド"
    assert hits[0].cn_title == "团子大家族"

    rec = provider.fetch("v4")
    assert rec is not None
    assert rec.source == "vndb"
    assert rec.original_title == "クラナド"
    assert rec.rating == 8.8
    assert rec.developers == ["Key"]
    assert rec.tags == ["Drama", "Romance"]
    assert rec.release_date == "2004-04-28"


def test_vndb_provider_network_failure_returns_empty(monkeypatch):
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr("core.metadata.providers.vndb.requests.post", fake_post)
    provider = VndbProvider()
    assert provider.search("CLANNAD") == []
    assert provider.fetch("v4") is None


def test_bangumi_provider_search_and_fetch_with_token(monkeypatch):
    seen_headers = []

    def fake_get(url, params=None, headers=None, timeout=None):
        seen_headers.append(headers or {})
        if "/search/subject/" in url:
            assert params["type"] == 4
            return _DummyResponse(
                {
                    "list": [
                        {
                            "id": 13,
                            "name": "CLANNAD",
                            "name_cn": "团子大家族",
                            "images": {"large": "https://lain.bgm.tv/pic/cover/l/13.jpg"},
                        }
                    ]
                }
            )
        if url.endswith("/v0/subjects/13"):
            return _DummyResponse(
                {
                    "id": 13,
                    "name": "CLANNAD",
                    "name_cn": "团子大家族",
                    "summary": "感动人心的作品",
                    "date": "2004-04-28",
                    "rating": {"score": 9.1},
                    "images": {"large": "https://lain.bgm.tv/pic/cover/l/13.jpg"},
                    "tags": [{"name": "Key"}, {"name": "催泪"}],
                    "infobox": [
                        {"key": "开发", "value": [{"v": "Key"}, {"v": "Visual Arts"}]}
                    ],
                }
            )
        return _DummyResponse({}, status_code=404)

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", fake_get)
    provider = BangumiProvider(token="secret-token")

    hits = provider.search("CLANNAD")
    assert len(hits) == 1
    assert hits[0].id == "13"
    assert hits[0].cn_title == "团子大家族"
    assert seen_headers[0]["User-Agent"] == BANGUMI_USER_AGENT
    assert seen_headers[0]["Authorization"] == "Bearer secret-token"

    rec = provider.fetch("13")
    assert rec is not None
    assert rec.title == "团子大家族"
    assert rec.original_title == "CLANNAD"
    assert rec.rating == 9.1
    assert rec.developers == ["Key", "Visual Arts"]
    assert rec.tags == ["Key", "催泪"]
    assert provider.fetch("999999") is None


def test_ymgal_provider_token_cache_and_401_refresh(monkeypatch):
    calls = []
    token_seq = iter(["tok-1", "tok-2"])

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers))
        if url.endswith("/oauth/token"):
            assert params["client_id"] == YMGAL_CLIENT_ID
            assert params["client_secret"] == YMGAL_CLIENT_SECRET
            return _DummyResponse({"access_token": next(token_seq), "expires_in": 3600})
        if url.endswith("/open/archive/search-game"):
            if headers["Authorization"] == "Bearer tok-1":
                return _DummyResponse({}, status_code=401)
            return _DummyResponse(
                {
                    "success": True,
                    "code": 0,
                    "data": {
                        "result": [
                            {
                                "gid": 1001,
                                "name": "サノバウィッチ",
                                "chineseName": "魔女的夜宴",
                                "mainImg": "https://img.ymgal.games/1001.jpg",
                            }
                        ]
                    },
                }
            )
        if url.endswith("/open/archive") and params and "gid" in params:
            return _DummyResponse(
                {
                    "success": True,
                    "code": 0,
                    "data": {
                        "game": {
                            "gid": 1001,
                            "name": "サノバウィッチ",
                            "chineseName": "魔女的夜宴",
                            "introduction": "柚子社作品",
                            "releaseDate": "2015-02-27",
                            "mainImg": "https://img.ymgal.games/1001.jpg",
                            "developerId": 77,
                        }
                    },
                }
            )
        if url.endswith("/open/archive") and params and params.get("orgId") == 77:
            return _DummyResponse(
                {
                    "success": True,
                    "code": 0,
                    "data": {"org": {"name": "ゆずソフト"}},
                }
            )
        raise AssertionError(f"Unexpected call: {url} {params}")

    monkeypatch.setattr("core.metadata.providers.ymgal.requests.get", fake_get)
    provider = YmgalProvider()

    hits = provider.search("魔女的夜宴")
    assert len(hits) == 1
    assert hits[0].id == "1001"
    assert hits[0].cn_title == "魔女的夜宴"

    # fetch 应复用 tok-2，不再重新请求 oauth/token
    rec = provider.fetch("1001")
    assert rec is not None
    assert rec.developers == ["ゆずソフト"]
    assert rec.release_date == "2015-02-27"
    token_calls = [c for c in calls if c[0].endswith("/oauth/token")]
    assert len(token_calls) == 2


def test_bangumi_retries_once_on_dropped_connection_but_not_timeout(monkeypatch):
    calls = []
    outcomes = [requests.exceptions.SSLError("eof"), "ok"]

    def fake_get(url, **_kwargs):
        calls.append(url)
        result = outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(bangumi.requests, "get", fake_get)
    assert bangumi._get_with_retry("https://example.invalid") == "ok"
    assert len(calls) == 2

    outcomes[:] = [requests.ConnectTimeout("slow"), "unused"]
    with pytest.raises(requests.ConnectTimeout):
        bangumi._get_with_retry("https://example.invalid")
    assert len(calls) == 3

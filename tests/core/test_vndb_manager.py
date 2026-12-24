import requests

from core import config
from core.vndb_manager import VndbManager, VndbSearchError


class _FakeResponse:
    def __init__(self, payload, status_error=None):
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self):
        if self._status_error is not None:
            raise self._status_error

    def json(self):
        return self._payload


def test_fetch_and_store_vn_requests_and_parses_developers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "COVERS_DIR", tmp_path / "covers")
    captured = {}

    def _fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _FakeResponse(
            {
                "results": [
                    {
                        "id": "v4",
                        "title": "CLANNAD",
                        "titles": [{"lang": "ja", "title": "クラナド"}],
                        "developers": [
                            {"name": "Key"},
                            {"name": " "},
                            {"name": "Key"},
                            {"name": "Visual Arts"},
                        ],
                    }
                ]
            }
        )

    monkeypatch.setattr("core.vndb_manager.requests.post", _fake_post)

    results = VndbManager.fetch_and_store_vn(vndb_id="v4")
    assert results is not None and len(results) == 1
    assert "developers.name" in captured["json"]["fields"]
    assert captured["json"]["filters"] == ["id", "=", "v4"]
    assert results[0]["developers"] == ["Key", "Visual Arts"]


def test_search_vn_titles_fields_timeout_and_error_kinds(monkeypatch):
    captured = {}

    class _StatusResponse(_FakeResponse):
        def __init__(self, payload, status_code=200, status_error=None):
            super().__init__(payload, status_error=status_error)
            self.status_code = status_code

    def _ok_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _StatusResponse(
            {
                "results": [
                    {
                        "id": "v4",
                        "title": "CLANNAD",
                        "alttitle": "クラナド",
                        "titles": [{"title": "CLANNAD"}],
                    }
                ]
            }
        )

    monkeypatch.setattr("core.vndb_manager.requests.post", _ok_post)
    # 确保不触发封面下载
    monkeypatch.setattr(
        "core.vndb_manager.requests.get",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("should not download covers")),
    )

    ok_res = VndbManager.search_vn_titles("CLANNAD")
    assert ok_res.error == VndbSearchError.NONE
    assert len(ok_res.results) == 1
    assert captured["timeout"] == 5
    assert captured["json"]["fields"] == "id, title, alttitle, titles.title"

    # 空查询不发网络请求
    captured.clear()
    empty_query = VndbManager.search_vn_titles("   ")
    assert empty_query.error == VndbSearchError.EMPTY
    assert captured == {}

    # 无结果
    monkeypatch.setattr(
        "core.vndb_manager.requests.post",
        lambda *_a, **_kw: _StatusResponse({"results": []}),
    )
    empty_res = VndbManager.search_vn_titles("UnknownGame")
    assert empty_res.error == VndbSearchError.EMPTY
    assert empty_res.results == []

    # 429 限流
    monkeypatch.setattr(
        "core.vndb_manager.requests.post",
        lambda *_a, **_kw: _StatusResponse({}, status_code=429),
    )
    rate_res = VndbManager.search_vn_titles("CLANNAD")
    assert rate_res.error == VndbSearchError.RATE_LIMITED

    # 网络超时
    def _timeout_post(*_a, **_kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr("core.vndb_manager.requests.post", _timeout_post)
    net_res = VndbManager.search_vn_titles("CLANNAD")
    assert net_res.error == VndbSearchError.NETWORK

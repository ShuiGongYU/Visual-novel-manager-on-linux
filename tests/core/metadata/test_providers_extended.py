from __future__ import annotations

from core.metadata.providers.bangumi import BangumiProvider
from core.metadata.providers.vndb import VndbProvider
from core.metadata.providers.ymgal import YmgalProvider
from core.metadata.rate_limiter import SlidingWindowRateLimiter


class _FakeResp:
    def __init__(self, data, status_code: int = 200):
        self._data = data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def test_vndb_provider_extended_pagination_and_release_selection(monkeypatch):
    calls: list[str] = []

    def _fake_post(url, json=None, timeout=10.0):
        calls.append(url)
        if url.endswith("/vn"):
            return _FakeResp(
                {
                    "results": [
                        {
                            "id": "v27448",
                            "title": "ATRI",
                            "titles": [{"lang": "ja", "title": "ATRI -My Dear Moments-"}],
                            "released": "2020-06-19",
                            "rating": 81.5,
                            "length": 3,
                            "length_minutes": 720,
                            "description": "Nice VN",
                            "image": {"url": "https://t.vndb.org/cv/1.jpg", "sexual": 1.2, "violence": 0},
                            "developers": [{"name": "Frontwing"}],
                            "tags": [
                                {"name": "Sci-Fi", "rating": 2.8, "spoiler": 0, "category": "cont"},
                                {"name": "PlotTwist", "rating": 1.5, "spoiler": 2, "category": "cont"},
                            ],
                            "screenshots": [
                                {"url": "https://t.vndb.org/sf/1.jpg", "thumbnail": "https://t.vndb.org/st/1.jpg", "sexual": 1.0, "violence": 0},
                                {"url": "https://t.vndb.org/sf/2.jpg", "thumbnail": "https://t.vndb.org/st/2.jpg", "sexual": 0.2, "violence": 0.5},
                            ],
                            "staff": [
                                {"id": "s1", "name": "Konno Asuta", "original": "紺野アスタ", "role": "scenario", "note": ""},
                            ],
                            "va": [
                                {"character": {"id": "c1"}, "staff": {"id": "s2", "name": "Hikaru Akao", "original": "赤尾ひかる"}},
                            ],
                        }
                    ]
                }
            )
        if url.endswith("/release"):
            return _FakeResp(
                {
                    "more": False,
                    "results": [
                        {
                            "id": "r1",
                            "title": "ATRI Demo",
                            "engine": "Kirikiri",
                            "patch": False,
                            "vns": [{"id": "v27448", "rtype": "trial"}],
                            "extlinks": [{"name": "steam", "id": "111111", "url": "https://store.steampowered.com/app/111111/"}],
                        },
                        {
                            "id": "r2",
                            "title": "ATRI Soundtrack",
                            "engine": "",
                            "patch": False,
                            "vns": [{"id": "v27448", "rtype": "complete"}],
                            "extlinks": [{"name": "steam", "id": "222222", "url": "https://store.steampowered.com/app/222222/"}],
                        },
                        {
                            "id": "r3",
                            "title": "ATRI Full",
                            "engine": "Kirikiri",
                            "patch": False,
                            "vns": [{"id": "v27448", "rtype": "complete"}],
                            "extlinks": [{"name": "steam", "id": "1230140", "url": "https://store.steampowered.com/app/1230140/"}],
                        },
                        {
                            "id": "r4",
                            "title": "ATRI Other",
                            "engine": "Unity",
                            "patch": False,
                            "vns": [{"id": "v27448", "rtype": "complete"}],
                            "extlinks": [],
                        },
                    ],
                }
            )
        if url.endswith("/character"):
            page = (json or {}).get("page", 1)
            if page == 1:
                return _FakeResp(
                    {
                        "more": True,
                        "results": [
                            {
                                "id": "c1",
                                "name": "ATRI",
                                "original": "アトリ",
                                "description": "Robot",
                                "image": {"url": "https://t.vndb.org/ch/1.jpg", "sexual": 0.0, "violence": 1.5},
                                "birthday": [8, 28],
                                "blood_type": "ab",
                                "height": 145,
                                "weight": 38,
                                "bust": 72,
                                "waist": 52,
                                "hips": 74,
                                "vns": [{"id": "v27448", "role": "main"}],
                            }
                        ],
                    }
                )
            return _FakeResp(
                {
                    "more": False,
                    "results": [
                        {
                            "id": "c2",
                            "name": "Natsuki",
                            "original": "夏生",
                            "vns": [{"id": "v27448", "role": "main"}],
                        }
                    ],
                }
            )
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr("core.metadata.providers.vndb.requests.post", _fake_post)
    limiter = SlidingWindowRateLimiter(max_requests=200, window_seconds=300.0)
    rec = VndbProvider(rate_limiter=limiter).fetch("v27448")
    assert rec is not None
    assert rec.detail is not None
    assert rec.detail.length == 3
    assert rec.detail.length_minutes == 720
    assert rec.detail.engine == "Kirikiri"
    assert rec.detail.steam_id == "1230140"
    assert rec.detail.screenshots[0].sensitive is True
    assert rec.detail.screenshots[1].sensitive is False
    assert len(rec.detail.characters) == 2
    assert rec.detail.characters[0].voice_actors == ["赤尾ひかる"]
    assert rec.detail.characters[0].birthday == "08-28"
    assert rec.detail.characters[0].measurements == "B72/W52/H74"
    assert rec.detail.characters[0].image.sensitive is True
    assert rec.detail.staff[0].role == "scenario"
    # /vn + /release + 2 pages of /character = 4 requests
    assert len(calls) == 4


def test_vndb_secondary_failure_does_not_fail_main(monkeypatch):
    def _fake_post(url, json=None, timeout=10.0):
        if url.endswith("/vn"):
            return _FakeResp({"results": [{"id": "v1", "title": "Test", "rating": "bad"}]})
        raise RuntimeError("boom")

    monkeypatch.setattr("core.metadata.providers.vndb.requests.post", _fake_post)
    rec = VndbProvider().fetch("v1")
    assert rec is not None
    assert rec.title == "Test"
    assert rec.rating == 0.0
    assert rec.detail is not None
    assert rec.detail.engine == ""
    assert rec.detail.characters == []


def test_bangumi_provider_nsfw_characters_and_persons(monkeypatch):
    def _fake_get(url, headers=None, timeout=10.0):
        if url.endswith("/v0/subjects/297264/characters"):
            return _FakeResp(
                [
                    {
                        "id": 10,
                        "name": "アトリ",
                        "relation": "主角",
                        "summary": "高性能机器人少女",
                        "actors": [{"name": "赤尾ひかる"}, {"name": "没有人"}],
                        "images": {"large": "https://lain.bgm.tv/c/l/10.jpg", "medium": "https://lain.bgm.tv/c/m/10.jpg"},
                    }
                ]
            )
        if url.endswith("/v0/subjects/297264/persons"):
            return _FakeResp([{"id": 20, "name": "紺野アスタ", "relation": "剧本"}])
        return _FakeResp(
            {
                "id": 297264,
                "name": "ATRI",
                "name_cn": "亚托莉",
                "summary": "中文简介",
                "date": "2020-06-19",
                "nsfw": True,
                "rating": {"score": 8.4},
                "images": {"large": "https://lain.bgm.tv/cover.jpg"},
                "tags": [{"name": "Galgame"}],
            }
        )

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", _fake_get)
    rec = BangumiProvider().fetch("297264")
    assert rec is not None
    assert rec.detail is not None
    assert rec.detail.descriptions == {"bangumi": "中文简介"}
    assert rec.detail.ratings == {"bangumi": 8.4}
    assert rec.detail.characters[0].image.sensitive is True
    assert rec.detail.characters[0].description == "高性能机器人少女"
    assert rec.detail.characters[0].voice_actors == ["赤尾ひかる"]
    assert rec.detail.staff[0].role == "剧本"


def test_bangumi_secondary_failure_does_not_fail_main(monkeypatch):
    def _fake_get(url, headers=None, timeout=10.0):
        if "/characters" in url or "/persons" in url:
            return _FakeResp({}, status_code=500)
        return _FakeResp({"id": 1, "name": "G", "summary": "S", "rating": None, "images": None})

    monkeypatch.setattr("core.metadata.providers.bangumi.requests.get", _fake_get)
    rec = BangumiProvider().fetch("1")
    assert rec is not None
    assert rec.detail is not None
    assert rec.detail.characters == []
    assert rec.detail.staff == []


def test_ymgal_provider_populates_detail(monkeypatch):
    def _fake_request_json(self, path, params=None):
        if params and "gid" in params:
            return {
                "success": True,
                "data": {"game": {"gid": 99, "name": "Test", "chineseName": "测试", "introduction": "月幕简介", "releaseDate": "2022-01-01"}},
            }
        return {"success": False}

    monkeypatch.setattr(YmgalProvider, "_request_json", _fake_request_json)
    rec = YmgalProvider().fetch("99")
    assert rec is not None
    assert rec.detail is not None
    assert rec.detail.descriptions == {"ymgal": "月幕简介"}
    assert rec.detail.release_date == "2022-01-01"

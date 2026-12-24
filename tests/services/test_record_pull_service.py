from __future__ import annotations

import logging

import pytest

from core.accounts import credentials
from core.accounts.bangumi_client import BangumiAccountClient, BangumiCollection
from core.accounts.collection_sync import (
    PLATFORM_BANGUMI,
    PLATFORM_VNDB,
    RemoteCollectionState,
)
from core.accounts.errors import AccountError, AccountErrorKind
from core.accounts.vndb_client import VndbAccountClient, VndbListEntry
from core.model.game_card import GameCard
from core.model.game_notes import sync_notes_and_comment
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.record_pull_service import RecordPullService
from services.accounts.workers import RecordPullWorker


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = "{}"):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _FakeSession:
    def __init__(self, responses: list[_FakeResponse]):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self._responses.pop(0)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self._responses.pop(0)


def test_vndb_list_ulist_entries_pagination_and_failure():
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                {
                    "results": [{"id": "v1", "vote": 80, "notes": "n1", "labels": [{"id": 2}]}],
                    "more": True,
                },
            ),
            _FakeResponse(
                200,
                {
                    "results": [{"id": "v2", "vote": 90, "notes": "n2", "labels": [{"id": 3}]}],
                    "more": False,
                },
            ),
        ]
    )
    client = VndbAccountClient("tok", session=session)
    entries = client.list_ulist_entries(user_id="u1", page_size=1)
    assert set(entries.keys()) == {"v1", "v2"}
    assert entries["v1"].vote == 80
    assert entries["v2"].label_ids == (3,)

    # 第二页失败时整体抛错，绝不当成未收藏
    bad_session = _FakeSession(
        [
            _FakeResponse(200, {"results": [{"id": "v1", "vote": 70, "labels": []}], "more": True}),
            _FakeResponse(500, {"error": "boom"}),
        ]
    )
    with pytest.raises(AccountError) as exc_info:
        VndbAccountClient("tok", session=bad_session).list_ulist_entries(user_id="u1")
    assert exc_info.value.kind == AccountErrorKind.NETWORK


def test_bangumi_list_collections_pagination_and_incomplete_error():
    session = _FakeSession(
        [
            _FakeResponse(
                200,
                {
                    "data": [{"id": 101, "interest": {"type": 2, "rate": 9, "comment": "c1", "private": True}}],
                    "total": 2,
                },
            ),
            _FakeResponse(
                200,
                {
                    "data": [{"id": 102, "interest": {"type": 3, "rate": 8, "comment": "", "private": False}}],
                    "total": 2,
                },
            ),
        ]
    )
    client = BangumiAccountClient("tok", session=session)
    cols = client.list_collections(subject_type=4, limit=1)
    assert set(cols.keys()) == {"101", "102"}
    assert cols["101"].private is True
    assert cols["102"].collection_type == 3

    # offset < total 但返回空 data 视为截断异常
    bad_session = _FakeSession(
        [
            _FakeResponse(
                200,
                {
                    "data": [{"id": 101, "interest": {"type": 2, "rate": 9}}],
                    "total": 5,
                },
            ),
            _FakeResponse(200, {"data": [], "total": 5}),
        ]
    )
    with pytest.raises(AccountError) as exc_info:
        BangumiAccountClient("tok", session=bad_session).list_collections(subject_type=4, limit=1)
    assert exc_info.value.kind == AccountErrorKind.NETWORK


def test_sync_notes_preserve_previous_keeps_original_without_duplicates():
    notes = [{"id": "n1", "text": "Old uploaded", "created_at": "t1", "updated_at": "t1"}]
    next_notes, pub_id, comment = sync_notes_and_comment(
        notes,
        "n1",
        "New online",
        prefer_comment=True,
        preserve_previous=True,
    )
    assert len(next_notes) == 2
    assert next_notes[0]["text"] == "Old uploaded"
    assert next_notes[0]["id"] != pub_id
    assert pub_id != "n1"
    assert comment == "New online"

    # 文本相同不重复保留
    same_notes, same_pub, same_comment = sync_notes_and_comment(
        next_notes,
        pub_id,
        "Old uploaded",
        prefer_comment=True,
        preserve_previous=True,
    )
    assert len(same_notes) == 2
    assert same_pub == "n1"
    assert same_comment == "Old uploaded"


def test_record_pull_rules_wishlist_dropped_empty_and_busy_skip():
    service = RecordPullService(accounts_service=object())
    games = {
        "FillGame": GameCard(name="FillGame", path="/a.exe", prefix="p", vndb="v1", status="not_started", my_rating=0),
        "OverwriteGame": GameCard(
            name="OverwriteGame",
            path="/b.exe",
            prefix="p",
            vndb="",
            bangumi="101",
            status="playing",
            my_rating=7,
            notes=[{"id": "n1", "text": "Local note", "created_at": "t1", "updated_at": "t1"}],
            public_note_id="n1",
            comment="Local note",
        ),
        "WishGame": GameCard(name="WishGame", path="/c.exe", prefix="p", vndb="", bangumi="102", status="playing", my_rating=6),
        "BusyGame": GameCard(name="BusyGame", path="/d.exe", prefix="p", vndb="", bangumi="103", status="not_started"),
        "MissingGame": GameCard(name="MissingGame", path="/e.exe", prefix="p", vndb="", bangumi="104", status="playing"),
    }

    plan_vndb = service.build_plan_single(
        games,
        PLATFORM_VNDB,
        {
            "v1": RemoteCollectionState(platform=PLATFORM_VNDB, exists=True, status="on_hold", rating=8, comment="Hi"),
        },
    )
    assert len(plan_vndb.diffs) == 1
    assert plan_vndb.diffs[0].has_overwrite is False
    assert plan_vndb.diffs[0].has_fill is True
    updates_fill = service.build_apply_updates(games["FillGame"], plan_vndb.diffs[0], overwrite=False)
    assert updates_fill["status"] == "on_hold"
    assert updates_fill["my_rating"] == 8
    assert updates_fill["comment"] == "Hi"

    plan_bgm = service.build_plan_single(
        games,
        PLATFORM_BANGUMI,
        {
            "101": RemoteCollectionState(
                platform=PLATFORM_BANGUMI, exists=True, status="completed", rating=9, comment="Remote note", private_comment=True
            ),
            # 想玩不改变本地状态；未评分和空短评不清空本地
            "102": RemoteCollectionState(
                platform=PLATFORM_BANGUMI, exists=True, status="not_started", rating=0, comment=""
            ),
            "103": RemoteCollectionState(
                platform=PLATFORM_BANGUMI, exists=True, status="completed", rating=9, comment=""
            ),
        },
        is_game_busy=lambda name: name == "BusyGame",
    )
    assert plan_bgm.uncollected_count == 1
    assert plan_bgm.skipped_busy_count == 1
    assert [d.game_name for d in plan_bgm.diffs] == ["OverwriteGame"]
    diff = plan_bgm.diffs[0]
    assert diff.has_overwrite is True
    assert {f.field for f in diff.overwrite_fields} == {"status", "rating", "comment"}

    # 只补空缺不覆盖已有值
    fill_only = service.build_apply_updates(games["OverwriteGame"], diff, overwrite=False)
    assert fill_only == {}

    # 覆盖时保留原文为仅本地短评
    overwritten = service.build_apply_updates(games["OverwriteGame"], diff, overwrite=True)
    assert overwritten["status"] == "completed"
    assert overwritten["my_rating"] == 9
    assert overwritten["comment"] == "Remote note"
    assert overwritten["private_comment"] is True
    assert len(overwritten["notes"]) == 2
    assert any(n["text"] == "Local note" and n["id"] != overwritten["public_note_id"] for n in overwritten["notes"])


def test_build_plan_imported_prefers_bangumi_without_mixing():
    service = RecordPullService(accounts_service=object())
    games = {
        "Both": GameCard(name="Both", path="/a.exe", prefix="p", vndb="v1", bangumi="101", status="not_started"),
        "VndbOnly": GameCard(name="VndbOnly", path="/b.exe", prefix="p", vndb="v2", bangumi="102", status="not_started"),
    }
    plan = service.build_plan_imported(
        games,
        ["Both", "VndbOnly"],
        {
            PLATFORM_BANGUMI: {
                "101": RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="completed", rating=0),
            },
            PLATFORM_VNDB: {
                "v1": RemoteCollectionState(platform=PLATFORM_VNDB, exists=True, status="playing", rating=9),
                "v2": RemoteCollectionState(platform=PLATFORM_VNDB, exists=True, status="on_hold", rating=7),
            },
        },
    )
    by_name = {d.game_name: d for d in plan.diffs}
    # Both 在 Bangumi 已收藏，只用 Bangumi（不混入 VNDB 的评分 9）
    assert by_name["Both"].platform == PLATFORM_BANGUMI
    assert [f.field for f in by_name["Both"].fill_fields] == ["status"]
    # VndbOnly 在 Bangumi 未收藏，回退到 VNDB
    assert by_name["VndbOnly"].platform == PLATFORM_VNDB
    assert {f.field for f in by_name["VndbOnly"].fill_fields} == {"status", "rating"}


def test_record_pull_worker_failure_log_excludes_secrets(tmp_path, caplog):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    credentials.save_bangumi_oauth_account(
        settings,
        access_token="secret-tok",
        refresh_token="secret-ref",
        expires_at=4_000_000_000,
        user_id="1",
        username="secret-user",
    )

    class _FailClient:
        def __init__(self, _token):
            pass

        def list_collections(self, *, subject_type: int = 4):
            raise AccountError(AccountErrorKind.NETWORK, "HTTP 503 secret-tok secret-user secret-note", status_code=503)

    accounts = AccountsService(settings=settings, bangumi_client_factory=_FailClient)
    service = RecordPullService(accounts, bangumi_client_factory=_FailClient)
    worker = RecordPullWorker(service, 1, [PLATFORM_BANGUMI])
    failed = []
    worker.failed.connect(lambda rid, plat, kind: failed.append((rid, plat, kind)))

    with caplog.at_level(logging.WARNING):
        worker.run()

    assert failed == [(1, PLATFORM_BANGUMI, AccountErrorKind.NETWORK.value)]
    assert "HTTP 503" in caplog.text
    assert "secret-tok" not in caplog.text
    assert "secret-user" not in caplog.text
    assert "secret-note" not in caplog.text

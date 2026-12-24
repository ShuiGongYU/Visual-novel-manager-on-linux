from __future__ import annotations

import logging

import pytest

from core.accounts import credentials
from core.accounts.bangumi_client import BangumiCollection
from core.accounts.errors import AccountError, AccountErrorKind
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.accounts.comment_publish_service import (
    ACTION_CLEAR,
    ACTION_PUBLISH,
    ACTION_STATE_SYNC,
    OUTCOME_CLEARED,
    OUTCOME_CLEAR_SKIPPED,
    OUTCOME_NEEDS_OVERWRITE,
    OUTCOME_NEEDS_STATUS,
    OUTCOME_PUBLISHED,
    OUTCOME_STATE_SKIPPED_NO_STATUS,
    OUTCOME_STATE_SYNCED,
    OUTCOME_UNCHANGED,
    CommentPublishRequest,
    CommentPublishService,
)
from services.accounts.workers import CommentPublishWorker


class _FakeBangumiClient:
    def __init__(self, collections: list[BangumiCollection], writes: list[dict], *, fail_on_write: Exception | None = None):
        self._collections = collections
        self._writes = writes
        self._fail_on_write = fail_on_write

    def get_collection(self, subject_id: str) -> BangumiCollection:
        return self._collections.pop(0)

    def upsert_collection(self, subject_id: str, **kwargs) -> None:
        if self._fail_on_write is not None:
            raise self._fail_on_write
        self._writes.append({"subject_id": subject_id, **kwargs})


def _make_settings(tmp_path, *, logged_in: bool = True) -> SettingsManager:
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    if logged_in:
        credentials.save_bangumi_oauth_account(
            settings,
            access_token="secret-bgm-token",
            refresh_token="secret-refresh",
            expires_at=4_000_000_000,
            user_id="1001",
            username="secret-user",
        )
    return settings


def _make_service(tmp_path, collections, writes, *, logged_in: bool = True, fail_on_write=None):
    settings = _make_settings(tmp_path, logged_in=logged_in)
    factory = lambda _token: _FakeBangumiClient(collections, writes, fail_on_write=fail_on_write)
    accounts = AccountsService(settings=settings, bangumi_client_factory=factory)
    return CommentPublishService(accounts, bangumi_client_factory=factory)


def _req(**overrides) -> CommentPublishRequest:
    base = dict(
        request_id=1,
        game_name="ATRI",
        bangumi_id="297264",
        action=ACTION_PUBLISH,
        comment="Nice VN",
        previous_comment="",
        local_status="playing",
        private_comment=False,
    )
    base.update(overrides)
    return CommentPublishRequest(**base)


def test_uncollected_not_started_requests_status(tmp_path):
    writes = []
    service = _make_service(tmp_path, [BangumiCollection(exists=False)], writes)
    result = service.execute(_req(local_status="not_started"))
    assert result.outcome == OUTCOME_NEEDS_STATUS
    assert writes == []


def test_uncollected_with_mapped_status_posts_collection(tmp_path):
    writes = []
    service = _make_service(tmp_path, [BangumiCollection(exists=False)], writes)
    result = service.execute(_req(local_status="completed", private_comment=True))
    assert result.outcome == OUTCOME_PUBLISHED
    assert result.applied_status == ""
    assert writes == [
        {
            "subject_id": "297264",
            "collection_type": 2,
            "comment": "Nice VN",
            "private": True,
        }
    ]


def test_uncollected_with_chosen_status_returns_applied_status(tmp_path):
    writes = []
    service = _make_service(tmp_path, [BangumiCollection(exists=False)], writes)
    result = service.execute(_req(local_status="not_started", chosen_status="on_hold"))
    assert result.outcome == OUTCOME_PUBLISHED
    assert result.applied_status == "on_hold"
    assert writes == [
        {
            "subject_id": "297264",
            "collection_type": 4,
            "comment": "Nice VN",
            "private": None,
        }
    ]


def test_collected_patches_only_comment_and_respects_privacy(tmp_path):
    writes = []
    service = _make_service(
        tmp_path,
        [BangumiCollection(exists=True, collection_type=3, rate=9, comment="", private=True)],
        writes,
    )
    result = service.execute(_req(private_comment=False, chosen_status="completed"))
    assert result.outcome == OUTCOME_PUBLISHED
    assert result.applied_status == ""
    assert writes == [
        {
            "subject_id": "297264",
            "comment": "Nice VN",
            "private": None,
        }
    ]


def test_collected_same_comment_is_unchanged_without_write(tmp_path):
    writes = []
    service = _make_service(
        tmp_path,
        [BangumiCollection(exists=True, collection_type=3, rate=8, comment="Nice VN")],
        writes,
    )
    result = service.execute(_req())
    assert result.outcome == OUTCOME_UNCHANGED
    assert writes == []


def test_collected_different_comment_needs_overwrite_unless_edit_exception(tmp_path):
    writes = []
    service = _make_service(
        tmp_path,
        [
            BangumiCollection(exists=True, collection_type=3, comment="Other online"),
            BangumiCollection(exists=True, collection_type=3, comment="Old local"),
        ],
        writes,
    )
    res_conflict = service.execute(_req(comment="New local", previous_comment="Old local"))
    assert res_conflict.outcome == OUTCOME_NEEDS_OVERWRITE
    assert res_conflict.remote_comment == "Other online"
    assert writes == []

    res_edit = service.execute(_req(comment="New local", previous_comment="Old local"))
    assert res_edit.outcome == OUTCOME_PUBLISHED
    assert writes == [
        {
            "subject_id": "297264",
            "comment": "New local",
            "private": None,
        }
    ]


def test_overwrite_rechecks_remote_after_confirmation(tmp_path):
    writes = []
    service = _make_service(
        tmp_path,
        [
            BangumiCollection(exists=True, collection_type=3, comment="Changed again"),
            BangumiCollection(exists=True, collection_type=3, comment="Original remote"),
        ],
        writes,
    )
    res_reask = service.execute(
        _req(
            comment="New local",
            overwrite_confirmed=True,
            expected_remote_comment="Original remote",
        )
    )
    assert res_reask.outcome == OUTCOME_NEEDS_OVERWRITE
    assert res_reask.remote_comment == "Changed again"
    assert writes == []

    res_ok = service.execute(
        _req(
            comment="New local",
            overwrite_confirmed=True,
            expected_remote_comment="Original remote",
        )
    )
    assert res_ok.outcome == OUTCOME_PUBLISHED
    assert len(writes) == 1


def test_clear_only_when_remote_matches_previous(tmp_path):
    writes = []
    service = _make_service(
        tmp_path,
        [
            BangumiCollection(exists=True, collection_type=3, comment="Different"),
            BangumiCollection(exists=False),
            BangumiCollection(exists=True, collection_type=3, comment="Old local"),
        ],
        writes,
    )
    assert service.execute(_req(action=ACTION_CLEAR, comment="", previous_comment="Old local")).outcome == OUTCOME_CLEAR_SKIPPED
    assert service.execute(_req(action=ACTION_CLEAR, comment="", previous_comment="Old local")).outcome == OUTCOME_CLEAR_SKIPPED
    assert writes == []

    res = service.execute(_req(action=ACTION_CLEAR, comment="", previous_comment="Old local", private_comment=True))
    assert res.outcome == OUTCOME_CLEARED
    assert writes == [
        {
            "subject_id": "297264",
            "comment": "",
            "private": True,
        }
    ]


def test_missing_id_and_not_logged_in_errors(tmp_path):
    service_logged_in = _make_service(tmp_path, [], [], logged_in=True)
    with pytest.raises(AccountError) as exc_info:
        service_logged_in.execute(_req(bangumi_id=""))
    assert exc_info.value.kind == AccountErrorKind.NO_ID

    service_guest = _make_service(tmp_path, [], [], logged_in=False)
    with pytest.raises(AccountError) as exc_info2:
        service_guest.execute(_req())
    assert exc_info2.value.kind == AccountErrorKind.NOT_LOGGED_IN


def test_worker_failure_log_excludes_sensitive_data(tmp_path, caplog):
    err = AccountError(AccountErrorKind.NETWORK, "HTTP 502 secret-bgm-token secret-user secret-comment", status_code=502)
    service = _make_service(
        tmp_path,
        [BangumiCollection(exists=True, collection_type=3, comment="")],
        [],
        fail_on_write=err,
    )
    worker = CommentPublishWorker(service, _req(comment="secret-comment"))
    failed = []
    worker.failed.connect(lambda rid, kind, action: failed.append((rid, kind, action)))

    with caplog.at_level(logging.WARNING):
        worker.run()

    assert failed == [(1, AccountErrorKind.NETWORK.value, ACTION_PUBLISH)]
    log_text = caplog.text
    assert "HTTP 502" in log_text
    assert "secret-bgm-token" not in log_text
    assert "secret-user" not in log_text
    assert "secret-comment" not in log_text


def test_same_comment_still_applies_private_flag(tmp_path):
    writes = []
    remote = BangumiCollection(exists=True, collection_type=2, comment="Nice VN", private=False)
    service = _make_service(tmp_path, [remote], writes)
    result = service.execute(_req(private_comment=True))
    assert result.outcome == OUTCOME_PUBLISHED
    assert writes == [{"subject_id": "297264", "comment": "Nice VN", "private": True}]


def test_state_sync_collected_sends_only_changed_fields_without_private_or_comment(tmp_path):
    writes = []
    collections = [
        BangumiCollection(exists=True, collection_type=3, rate=6, comment="keep", private=True),
        BangumiCollection(exists=True, collection_type=3, rate=6, comment="keep", private=True),
        BangumiCollection(exists=True, collection_type=2, rate=6, comment="keep", private=True),
    ]
    service = _make_service(tmp_path, collections, writes)

    res_status = service.execute(
        _req(action=ACTION_STATE_SYNC, status_value="completed", rating_value=None, private_comment=True)
    )
    assert res_status.outcome == OUTCOME_STATE_SYNCED
    assert writes[-1] == {"subject_id": "297264", "collection_type": 2}

    res_rate = service.execute(
        _req(action=ACTION_STATE_SYNC, status_value=None, rating_value=9, private_comment=False)
    )
    assert res_rate.outcome == OUTCOME_STATE_SYNCED
    assert writes[-1] == {"subject_id": "297264", "rate": 9}

    res_same = service.execute(
        _req(action=ACTION_STATE_SYNC, status_value="completed", rating_value=6)
    )
    assert res_same.outcome == OUTCOME_UNCHANGED
    assert len(writes) == 2


def test_state_sync_uncollected_creates_or_skips_when_not_started(tmp_path):
    writes = []
    collections = [
        BangumiCollection(exists=False),
        BangumiCollection(exists=False),
    ]
    service = _make_service(tmp_path, collections, writes)

    res_skip = service.execute(
        _req(action=ACTION_STATE_SYNC, local_status="not_started", rating_value=8, status_value=None)
    )
    assert res_skip.outcome == OUTCOME_STATE_SKIPPED_NO_STATUS
    assert writes == []

    res_create = service.execute(
        _req(
            action=ACTION_STATE_SYNC,
            local_status="playing",
            local_rating=7,
            status_value="playing",
            private_comment=True,
        )
    )
    assert res_create.outcome == OUTCOME_STATE_SYNCED
    assert writes == [
        {
            "subject_id": "297264",
            "collection_type": 3,
            "rate": 7,
            "private": True,
        }
    ]


def test_state_sync_ignores_not_started_and_zero_rating_without_fetch(tmp_path):
    writes = []
    service = _make_service(tmp_path, [], writes)
    res = service.execute(_req(action=ACTION_STATE_SYNC, status_value="not_started", rating_value=0))
    assert res.outcome == OUTCOME_UNCHANGED
    assert writes == []

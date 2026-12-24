from __future__ import annotations

import json
import logging
import threading
import time
from types import SimpleNamespace

import pytest
import requests

from core import config
from core.accounts import credentials
from core.accounts.bangumi_client import BangumiAccountClient, BangumiTokenBundle, BangumiUserInfo
from core.accounts.errors import AccountError, AccountErrorKind
from core.settings_manager import SettingsManager
from services.accounts.accounts_service import AccountsService
from services.settings_service import SettingsService


def _make_settings(tmp_path):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    return settings


def test_concurrent_refresh_runs_once(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_ID, "cid")
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_SECRET, "csec")
    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))

    credentials.save_bangumi_oauth_account(
        settings,
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=1000,
        user_id="1",
        username="alice",
    )

    calls = 0
    calls_lock = threading.Lock()

    class _FakeClient:
        def refresh_access_token(self, **kwargs):
            nonlocal calls
            time.sleep(0.08)
            with calls_lock:
                calls += 1
            return BangumiTokenBundle(
                access_token="new-access",
                refresh_token="new-refresh",
                expires_at=5000,
                user_id="1",
            )

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _FakeClient(),
        clock=lambda: 950.0,
    )

    results = []
    threads = [threading.Thread(target=lambda: results.append(service.ensure_bangumi_token())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=3)

    assert calls == 1
    assert results == ["new-access"] * 4


def test_refresh_failure_marks_reauth_required(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_ID, "cid")
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_SECRET, "csec")
    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))

    credentials.save_bangumi_oauth_account(
        settings,
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=1000,
        user_id="1",
        username="alice",
    )

    class _FailingClient:
        def refresh_access_token(self, **kwargs):
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "expired")

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _FailingClient(),
        clock=lambda: 999.0,
    )
    with pytest.raises(AccountError) as exc_info:
        service.ensure_bangumi_token()
    assert exc_info.value.kind == AccountErrorKind.INVALID_TOKEN
    assert service.bangumi_state().reauth_required is True


def test_logout_clears_credentials_and_avatar(tmp_path):
    settings = _make_settings(tmp_path)
    SettingsService.write(
        settings,
        f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}",
        "keep-manual",
    )
    avatar = tmp_path / "bangumi.png"
    avatar.write_bytes(b"png")
    credentials.save_bangumi_oauth_account(
        settings,
        access_token="acc",
        refresh_token="ref",
        expires_at=9999999999,
        user_id="1",
        username="alice",
        avatar_path=str(avatar),
    )

    service = AccountsService(settings=settings, avatar_dir=tmp_path)
    service.logout_bangumi()

    assert not avatar.exists()
    state = service.bangumi_state()
    assert state.oauth_logged_in is False
    assert state.manual_token == "keep-manual"


def test_refresh_does_not_restore_logged_out_account(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_ID, "cid")
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_SECRET, "csec")
    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))

    credentials.save_bangumi_oauth_account(
        settings,
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=1000,
        user_id="1",
        username="alice_id",
        nickname="Alice",
    )

    class _SlowClient:
        def refresh_access_token(self, **kwargs):
            # 模拟续期请求进行中用户点击了退出登录
            credentials.clear_bangumi_oauth_account(settings)
            return BangumiTokenBundle(
                access_token="new-access",
                refresh_token="new-refresh",
                expires_at=5000,
                user_id="1",
            )

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _SlowClient(),
        clock=lambda: 999.0,
    )
    with pytest.raises(AccountError) as exc_info:
        service.ensure_bangumi_token()
    assert exc_info.value.kind == AccountErrorKind.NOT_LOGGED_IN
    assert service.bangumi_state().oauth_logged_in is False


def test_metadata_token_degrades_when_login_unusable(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    service = AccountsService(settings=settings, avatar_dir=tmp_path / "avatars")
    assert service.metadata_bangumi_token() == ""

    SettingsService.write(
        settings,
        f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}",
        "manual-token",
    )
    credentials.save_bangumi_oauth_account(
        settings, access_token="oauth", refresh_token="refresh", expires_at=2**31
    )
    assert service.metadata_bangumi_token() == "oauth"

    # 已过期且无法续期
    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))
    monkeypatch.delenv(credentials.ENV_BANGUMI_CLIENT_ID, raising=False)
    monkeypatch.delenv(credentials.ENV_BANGUMI_CLIENT_SECRET, raising=False)
    credentials.save_bangumi_oauth_account(
        settings, access_token="oauth", refresh_token="refresh", expires_at=1000
    )
    assert service.metadata_bangumi_token() == "manual-token"
    assert service.bangumi_state().reauth_required is True

    # 退出登录不影响手填 Token
    service.logout_bangumi()
    assert service.metadata_bangumi_token() == "manual-token"


def _run_bangumi_login(monkeypatch, tmp_path, client):
    from services.accounts import workers

    class _Server:
        def __init__(self, **_kwargs):
            pass

        def start(self):
            return 18456

        def wait_for_callback(self, **_kwargs):
            return SimpleNamespace(code="SECRET-code")

        def close(self):
            pass

    monkeypatch.setattr(workers, "BangumiOAuthCallbackServer", _Server)
    monkeypatch.setattr(
        workers,
        "load_bangumi_app_credentials",
        lambda: credentials.BangumiAppCredentials("cid", "SECRET-app"),
    )
    service = AccountsService(settings=_make_settings(tmp_path), avatar_dir=tmp_path / "avatars")
    worker = workers.BangumiOAuthWorker(service, client_factory=lambda _tok: client)
    succeeded, failed = [], []
    worker.login_succeeded.connect(succeeded.append)
    worker.login_failed.connect(lambda *args: failed.append(args))
    worker.run()
    return succeeded, failed


def test_bangumi_login_succeeds_without_fetching_profile(monkeypatch, tmp_path):
    get_me_calls = 0

    class _Client:
        def exchange_code(self, **_kwargs):
            return BangumiTokenBundle(access_token="acc", refresh_token="ref", expires_at=9, user_id="7")

        def get_me(self):
            nonlocal get_me_calls
            get_me_calls += 1
            raise AssertionError("login should not call get_me")

    succeeded, failed = _run_bangumi_login(monkeypatch, tmp_path, _Client())

    assert failed == []
    assert get_me_calls == 0
    assert succeeded == [{"access_token": "acc", "refresh_token": "ref", "expires_at": 9, "user_id": "7"}]


def test_profile_worker_retries_network_and_saves_profile_and_avatar(monkeypatch, tmp_path):
    from services.accounts import workers

    monkeypatch.setattr(workers, "_PROFILE_RETRY_DELAYS", (0.0, 0.0))
    settings = _make_settings(tmp_path)
    credentials.save_bangumi_oauth_account(
        settings, access_token="acc", refresh_token="ref", expires_at=9999999999, user_id="7"
    )
    avatar_file = tmp_path / "avatars" / "bangumi.png"
    avatar_file.parent.mkdir(parents=True, exist_ok=True)
    avatar_file.write_bytes(b"png")

    calls = 0

    class _Client:
        def get_me(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise AccountError(AccountErrorKind.NETWORK, "timeout")
            return BangumiUserInfo(
                user_id="7", username="alice", nickname="Alice", avatar_url="https://example.com/a.png"
            )

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _Client(),
        avatar_fetcher=lambda _p, _u: str(avatar_file),
    )
    worker = workers.BangumiProfileWorker(service)
    updates = []
    worker.profile_updated.connect(lambda: updates.append(True))
    worker.run()

    state = service.bangumi_state()
    assert calls == 2
    assert len(updates) == 2
    assert state.username == "alice"
    assert state.nickname == "Alice"
    assert state.avatar_path == str(avatar_file)


def test_profile_worker_retries_avatar_only_without_refetching_profile(monkeypatch, tmp_path):
    from services.accounts import workers

    monkeypatch.setattr(workers, "_PROFILE_RETRY_DELAYS", (0.0, 0.0))
    settings = _make_settings(tmp_path)
    credentials.save_bangumi_oauth_account(
        settings, access_token="acc", refresh_token="ref", expires_at=9999999999, user_id="7"
    )
    avatar_file = tmp_path / "avatars" / "bangumi.png"
    avatar_file.parent.mkdir(parents=True, exist_ok=True)
    avatar_file.write_bytes(b"png")

    profile_calls = 0
    avatar_calls = 0

    class _Client:
        def get_me(self):
            nonlocal profile_calls
            profile_calls += 1
            return BangumiUserInfo(
                user_id="7", username="alice", nickname="Alice", avatar_url="https://example.com/a.png"
            )

    def _fetch(_p, _u):
        nonlocal avatar_calls
        avatar_calls += 1
        return "" if avatar_calls == 1 else str(avatar_file)

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _Client(),
        avatar_fetcher=_fetch,
    )
    worker = workers.BangumiProfileWorker(service)
    worker.run()

    assert profile_calls == 1
    assert avatar_calls == 2
    assert service.bangumi_state().avatar_path == str(avatar_file)


def test_profile_worker_does_not_retry_invalid_token_and_redacts_logs(monkeypatch, tmp_path, caplog):
    from services.accounts import workers

    monkeypatch.setattr(workers, "_PROFILE_RETRY_DELAYS", (0.0, 0.0))
    settings = _make_settings(tmp_path)
    credentials.save_bangumi_oauth_account(
        settings, access_token="SECRET-tok", refresh_token="ref", expires_at=9999999999, user_id="7"
    )
    calls = 0

    class _Client:
        def get_me(self):
            nonlocal calls
            calls += 1
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "SECRET-tok", status_code=401)

    service = AccountsService(
        settings=settings,
        avatar_dir=tmp_path / "avatars",
        bangumi_client_factory=lambda _tok: _Client(),
    )
    caplog.set_level(logging.WARNING)
    workers.BangumiProfileWorker(service).run()

    assert calls == 1
    assert "SECRET-tok" not in caplog.text
    assert "HTTP 401" in caplog.text


def test_save_bangumi_profile_guards_logout_account_switch_and_preserves_refreshed_token(tmp_path):
    settings = _make_settings(tmp_path)
    credentials.save_bangumi_oauth_account(
        settings, access_token="old-acc", refresh_token="old-ref", expires_at=100, user_id="7"
    )

    # 凭证已被续期，但 user_id 一致：写入资料且保留新凭证
    credentials.save_bangumi_oauth_account(
        settings, access_token="new-acc", refresh_token="new-ref", expires_at=999, user_id="7"
    )
    assert credentials.save_bangumi_profile(
        settings, expected_access_token="old-acc", user_id="7", username="alice", nickname="Alice"
    )
    state = credentials.load_bangumi_account(settings)
    assert state.access_token == "new-acc"
    assert state.refresh_token == "new-ref"
    assert state.expires_at == 999
    assert state.username == "alice"

    # 换了账号：拒绝写入
    credentials.save_bangumi_oauth_account(
        settings, access_token="other-acc", refresh_token="other-ref", expires_at=999, user_id="8", username="bob"
    )
    assert not credentials.save_bangumi_profile(
        settings, expected_access_token="old-acc", user_id="7", username="alice", nickname="Alice"
    )
    assert credentials.load_bangumi_account(settings).username == "bob"

    # 已退出：拒绝写入
    credentials.clear_bangumi_oauth_account(settings)
    assert not credentials.save_bangumi_profile(
        settings, expected_access_token="other-acc", user_id="8", username="bob", nickname="Bob"
    )


def test_fetch_avatar_deletes_file_after_logout(tmp_path):
    settings = _make_settings(tmp_path)
    credentials.save_bangumi_oauth_account(
        settings, access_token="acc", refresh_token="ref", expires_at=9999999999, user_id="7"
    )
    avatar_file = tmp_path / "avatars" / "bangumi.png"
    avatar_file.parent.mkdir(parents=True, exist_ok=True)

    def _fetch(_p, _u):
        avatar_file.write_bytes(b"png")
        credentials.clear_bangumi_oauth_account(settings)
        return str(avatar_file)

    service = AccountsService(settings=settings, avatar_dir=tmp_path / "avatars", avatar_fetcher=_fetch)
    info = BangumiUserInfo(user_id="7", username="alice", avatar_url="https://example.com/a.png")
    assert not service.fetch_and_save_bangumi_avatar(info)
    assert not avatar_file.exists()


def test_needs_bangumi_profile_ignores_manual_token(tmp_path):
    settings = _make_settings(tmp_path)
    service = AccountsService(settings=settings, avatar_dir=tmp_path / "avatars")
    SettingsService.write(
        settings,
        f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}",
        "manual-only",
    )
    assert not service.needs_bangumi_profile()

    credentials.save_bangumi_oauth_account(
        settings, access_token="acc", refresh_token="ref", expires_at=9999999999, user_id="7"
    )
    assert service.needs_bangumi_profile()

    credentials.save_bangumi_profile(
        settings, expected_access_token="acc", user_id="7", username="alice", avatar_path="/tmp/a.png"
    )
    assert not service.needs_bangumi_profile()


class _TokenResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return json.loads(self._body)


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (requests.ReadTimeout("SECRET-code SECRET-app"), "network, ReadTimeout, HTTP -"),
        (_TokenResponse(503, "SECRET-code"), "network, AccountError, HTTP 503"),
        (_TokenResponse(200, "<html>SECRET-code"), "network, JSONDecodeError, HTTP 200"),
        (RuntimeError("SECRET-code"), "RuntimeError"),
    ],
)
def test_bangumi_login_failure_logs_step_without_secrets(monkeypatch, tmp_path, caplog, outcome, expected):
    class _Session:
        def post(self, *_args, **_kwargs):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    caplog.set_level(logging.DEBUG)
    succeeded, failed = _run_bangumi_login(monkeypatch, tmp_path, BangumiAccountClient(session=_Session()))

    assert succeeded == []
    assert len(failed) == 1
    assert f"“换取凭证”失败: {expected}" in caplog.text
    assert "SECRET" not in caplog.text

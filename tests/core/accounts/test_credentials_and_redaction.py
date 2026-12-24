from __future__ import annotations

import json
import sys
import types

from core import config
from core.accounts import credentials
from core.accounts.errors import AccountError, AccountErrorKind
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.settings_service import SettingsService


def _make_settings(tmp_path):
    SettingsManager._instance = None
    SettingsManager._initialized = False
    settings = SettingsManager()
    settings.SETTINGS_FILE = tmp_path / ".userconf.json"
    settings._settings = {}
    return settings


def test_app_credentials_priority_generated_over_env(monkeypatch):
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_ID, "env-id")
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_SECRET, "env-secret")

    fake_mod = types.ModuleType("core.accounts.bangumi_app_creds")
    fake_mod.BANGUMI_CLIENT_ID = "gen-id"
    fake_mod.BANGUMI_CLIENT_SECRET = "gen-secret"
    monkeypatch.setitem(sys.modules, "core.accounts.bangumi_app_creds", fake_mod)

    creds = credentials.load_bangumi_app_credentials()
    assert creds.client_id == "gen-id"
    assert creds.client_secret == "gen-secret"
    assert "gen-secret" not in repr(creds)

    monkeypatch.delitem(sys.modules, "core.accounts.bangumi_app_creds", raising=False)
    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))
    env_creds = credentials.load_bangumi_app_credentials()
    assert env_creds.client_id == "env-id"
    assert env_creds.client_secret == "env-secret"


def test_secrets_do_not_leak_in_errors_or_export(tmp_path, monkeypatch):
    settings = _make_settings(tmp_path)
    credentials.save_vndb_account(
        settings,
        token="vndb-secret-xyz",
        user_id="u1",
        username="tester",
    )
    credentials.save_bangumi_oauth_account(
        settings,
        access_token="bgm-access-xyz",
        refresh_token="bgm-refresh-xyz",
        expires_at=1000,
        user_id="2",
        username="tester2",
    )
    assert "vndb-secret-xyz" not in repr(credentials.load_vndb_account(settings))
    assert "bgm-access-xyz" not in repr(credentials.load_bangumi_account(settings))
    assert "bgm-refresh-xyz" not in repr(credentials.load_bangumi_account(settings))

    err = AccountError(
        AccountErrorKind.NETWORK,
        "failed with vndb-secret-xyz and code-abc",
        secrets=("vndb-secret-xyz", "code-abc"),
    )
    assert "vndb-secret-xyz" not in str(err)
    assert "code-abc" not in str(err)

    from core.prefix_manager import PrefixManager

    monkeypatch.setattr(GameManager, "GAME_FILE", tmp_path / ".games.json")
    monkeypatch.setattr(PrefixManager, "resolve_prefix_info", staticmethod(lambda _name: {"name": "default"}))
    GameManager.add_game("/tmp/game.exe", "Demo", "default", "v123")
    exported = GameManager.export_game("Demo")
    dumped = json.dumps(exported)
    assert "vndb-secret-xyz" not in dumped
    assert "bgm-access-xyz" not in dumped
    assert "bgm-refresh-xyz" not in dumped


def test_generated_credentials_import_error_falls_back(monkeypatch):
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_ID, "env-id")
    monkeypatch.setenv(credentials.ENV_BANGUMI_CLIENT_SECRET, "env-secret")

    def _boom():
        raise PermissionError("root-owned 0600")

    monkeypatch.setattr(credentials, "_load_generated_app_credentials", lambda: ("", ""))
    creds = credentials.load_bangumi_app_credentials()
    assert creds.client_id == "env-id"
    assert creds.client_secret == "env-secret"

    import builtins

    real_import = builtins.__import__

    def _deny_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "core.accounts" and fromlist and "bangumi_app_creds" in fromlist:
            raise PermissionError("denied")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", _deny_import)
    assert credentials._load_generated_app_credentials() == ("", "")

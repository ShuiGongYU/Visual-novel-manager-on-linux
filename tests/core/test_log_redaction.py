from __future__ import annotations

import logging

import requests

from core import config
from core.accounts import redact_secrets as exported_redact_secrets
from core.gdrive_manager import GdriveManager
from core.log_redaction import (
    REDACTED,
    RedactingFormatter,
    clear_registered_secrets,
    describe_env,
    format_command,
    redact_secrets,
    redact_text,
    register_secret,
)
from core.settings_manager import SettingsManager


def test_accounts_reexports_redact_secrets():
    assert exported_redact_secrets is redact_secrets
    assert redact_secrets("token=abcdef", ["abcdef"]) == f"token={REDACTED}"


def test_redact_text_covers_saved_and_runtime_secrets_and_skips_short():
    settings = SettingsManager()
    settings.set(config.USER_CONF_SGDB_API_KEY, "sgdb-fake-key-12345")
    settings.set(config.USER_CONF_METADATA, {config.USER_CONF_METADATA_BANGUMI_TOKEN: "bgm-manual-98765"})
    settings.set(
        config.USER_CONF_ACCOUNTS,
        {
            config.USER_CONF_ACCOUNTS_VNDB_TOKEN: "vndb-secret-abcde",
            config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN: "bgm-access-11111",
            config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN: "bgm-refresh-22222",
        },
    )
    settings.set(
        config.USER_CONF_SAVEDATA,
        {
            config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET: "gd-client-sec-33333",
            config.USER_CONF_SAVEDATA_GDRIVE_REFRESH_TOKEN: "gd-refresh-tok-44444",
        },
    )
    register_secret("runtime-tok-55555")
    register_secret("12345")
    try:
        sample = (
            "sgdb-fake-key-12345 bgm-manual-98765 vndb-secret-abcde "
            "bgm-access-11111 bgm-refresh-22222 gd-client-sec-33333 "
            "gd-refresh-tok-44444 runtime-tok-55555 short=12345"
        )
        redacted = redact_text(sample)
        for secret in (
            "sgdb-fake-key-12345",
            "bgm-manual-98765",
            "vndb-secret-abcde",
            "bgm-access-11111",
            "bgm-refresh-22222",
            "gd-client-sec-33333",
            "gd-refresh-tok-44444",
            "runtime-tok-55555",
        ):
            assert secret not in redacted
        assert "short=12345" in redacted
    finally:
        clear_registered_secrets()


def test_redact_text_covers_url_params_json_and_auth_headers():
    samples = [
        "https://oauth2.googleapis.com/revoke?token=fake-url-tok&foo=bar",
        "https://example.com?access_token=aaa111&refresh_token=bbb222&id_token=ccc333",
        "https://example.com?client_secret=ddd444&api_key=eee555&apikey=fff666&key=ggg777",
        "https://example.com?code=hhh888&device_code=iii999&password=jjj000&secret=kkk111",
        '{"access_token": "json-tok-123", "client_secret": "json-sec-456"}',
        "body refresh_token=form-tok-222&grant_type=refresh_token",
        "{'refresh_token': 'dict-ref-789', 'password': 'dict-pwd-000'}",
        "Authorization: Bearer bearer-raw-token-999",
        "'authorization': 'Basic dXNlcjpwYXNz'",
    ]
    raw_secrets = [
        "fake-url-tok",
        "aaa111",
        "bbb222",
        "ccc333",
        "ddd444",
        "eee555",
        "fff666",
        "ggg777",
        "hhh888",
        "iii999",
        "jjj000",
        "kkk111",
        "json-tok-123",
        "json-sec-456",
        "form-tok-222",
        "dict-ref-789",
        "dict-pwd-000",
        "bearer-raw-token-999",
        "dXNlcjpwYXNz",
    ]
    for sample in samples:
        out = redact_text(sample)
        for secret in raw_secrets:
            assert secret not in out


def test_redact_text_keeps_env_config_and_code_fields_readable():
    for text in (
        "{'id': 'dxvk_hud', 'key': 'DXVK_HUD', 'value': 'full'}",
        "error_code='E_FAIL' exit_code: '1'",
        "run_external_script shlex tokens: ['run.sh', '--fast']",
        "[Ymgal] Token 返回 401，刷新后重试",
    ):
        assert redact_text(text) == text
    assert "abcdef" not in redact_text("{'bangumi_access_token': 'abcdef'}")


def test_redacting_formatter_scrubs_debug_warning_and_traceback():
    fake = "super-secret-token-xyz"
    register_secret(fake)
    formatter = RedactingFormatter("%(levelname)s %(message)s")
    try:
        for level in (logging.DEBUG, logging.WARNING):
            record = logging.LogRecord("t", level, __file__, 1, f"msg {fake}", (), None)
            assert fake not in formatter.format(record)
        try:
            raise RuntimeError(f"boom {fake}")
        except RuntimeError:
            import sys

            record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
            formatted = formatter.format(record)
            assert fake not in formatted
            assert REDACTED in formatted
    finally:
        clear_registered_secrets()


def test_describe_env_filters_and_redacts_sensitive_names():
    baseline = {"PATH": "/usr/bin", "HOME": "/home/u", "MY_UNRELATED": "keep-hidden"}
    env = {
        **baseline,
        "LANG": "ja_JP.UTF-8",
        "WINEPREFIX": "/pfx",
        "DXVK_HUD": "fps",
        "CHANGED_VAR": "new",
        "STEAM_API_KEY": "secret-val",
        "WINE_AUTH_TOKEN": "tok-val",
    }
    items = dict(describe_env(env, baseline=baseline))
    assert "PATH" not in items
    assert "MY_UNRELATED" not in items
    assert items["LANG"] == "ja_JP.UTF-8"
    assert items["WINEPREFIX"] == "/pfx"
    assert items["DXVK_HUD"] == "fps"
    assert items["CHANGED_VAR"] == "new"
    assert items["STEAM_API_KEY"] == REDACTED
    assert items["WINE_AUTH_TOKEN"] == REDACTED
    assert dict(describe_env({"OPENAI_APIKEY": "sk-1", "DB_PASS": "pw", "PWD": "/tmp"}, baseline={})) == {
        "OPENAI_APIKEY": REDACTED,
        "DB_PASS": REDACTED,
        "PWD": "/tmp",
    }


def test_format_command_hides_sensitive_env_arguments():
    text = format_command(
        ["flatpak-spawn", "--env=STEAM_API_KEY=abcdef123456", "--env=MY_PASSWORD=one two", "GH_TOKEN=xyz987",
         "--auth-key=opt-1111", "--password", "opt-2222", "--no-password", "--windowed",
         "--env=LANG=ja_JP.UTF-8", "/games/my game/start.exe"]
    )
    for leaked in ("abcdef123456", "one", "two", "xyz987", "opt-1111", "opt-2222"):
        assert leaked not in text
    assert "--env=LANG=ja_JP.UTF-8" in text
    assert "--windowed" in text
    assert "'/games/my game/start.exe'" in text
    assert "abcdef123456" not in redact_text("env STEAM_API_KEY=abcdef123456 game")


def test_gdrive_logout_warning_does_not_leak_token_url(monkeypatch, caplog):
    fake_token = "gdrive-revoke-secret-999999"
    settings = SettingsManager()
    settings.set(
        config.USER_CONF_SAVEDATA,
        {config.USER_CONF_SAVEDATA_GDRIVE_REFRESH_TOKEN: fake_token},
    )

    def _fail_post(url, params=None, **kwargs):
        raise requests.ConnectionError(f"failed for {url}?token={params['token']}")

    monkeypatch.setattr(requests, "post", _fail_post)
    with caplog.at_level(logging.WARNING):
        GdriveManager.logout()

    assert "ConnectionError" in caplog.text
    assert fake_token not in caplog.text

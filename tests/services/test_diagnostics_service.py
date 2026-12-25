from __future__ import annotations

import json
from pathlib import Path
import zipfile

import pytest

from core import config
from core.game_log import game_log_dir
from core.log_redaction import clear_registered_secrets, register_secret
from core.system_utils import SystemUtils
from services.diagnostics_service import (
    DiagnosticsWorker,
    build_diagnostics_zip,
    list_diagnostics_contents,
)


def _stub_system(monkeypatch):
    monkeypatch.setattr(
        SystemUtils,
        "get_system_info",
        staticmethod(lambda: {"app_version": "v0.6.2", "os": "Linux", "home": str(Path.home())}),
    )
    monkeypatch.setattr(
        SystemUtils,
        "get_software_support",
        staticmethod(lambda: {"vulkan_support": True, "gamescope": False}),
    )


def _seed_app_logs(count: int, *, crash_idx: int | None = None, empty_crash_idx: int | None = None):
    config.APP_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    for i in range(1, count + 1):
        stem = f"2026010{i}-120000-{i}"
        (config.APP_LOGS_DIR / f"{stem}.log").write_text(
            f"app log {i} token=secret-url-tok-{i}\n", encoding="utf-8"
        )
        if i == crash_idx:
            (config.APP_LOGS_DIR / f"{stem}.crash").write_text(
                "Fatal Python error at /home/alice/game.py\n", encoding="utf-8"
            )
        elif i == empty_crash_idx:
            (config.APP_LOGS_DIR / f"{stem}.crash").write_text("", encoding="utf-8")


def test_list_diagnostics_contents_with_and_without_game():
    assert list_diagnostics_contents() == ["system_info", "app_logs", "crash_logs"]
    assert list_diagnostics_contents("CLANNAD") == [
        "system_info",
        "app_logs",
        "crash_logs",
        "game_logs",
        "game_config",
        "prefix_config",
    ]


def test_build_diagnostics_zip_redacts_secrets_paths_and_uses_allowlist(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", "/home/alice")
    _stub_system(monkeypatch)
    fake_token = "diag-runtime-token-7777"
    fake_password = "diag-password-8888"
    register_secret(fake_token)
    try:
        _seed_app_logs(4, crash_idx=4, empty_crash_idx=3)
        gdir = game_log_dir("SecretGameTitle")
        gdir.mkdir(parents=True, exist_ok=True)
        for i in range(1, 7):
            (gdir / f"2026020{i}-100000-{i}.log").write_text(
                f"run {i} {fake_token} "
                f"Z:\\home\\alice\\Games\\g.exe "
                f"Z:\\\\home\\\\alice\\\\Games\\\\g.exe "
                f"users/alice/AppData users\\alice\\AppData "
                f"{{'AWS_ACCESS_KEY': 'dict-secret-5555'}} /mnt/Alice/x /mnt/b/home/alice/y "
                f"/run/media/alice/disk /home/alice/secret /home/alice. C:\\windows\\system32\n",
                encoding="utf-8",
            )

        config.GAMES_DATA.write_text(
            json.dumps(
                {
                    "SecretGameTitle": {
                        "path": "/home/alice/Games/g.exe",
                        "prefix": "main-pfx",
                        "vndb": "v1",
                        "comment": "private diary",
                        "my_rating": 9,
                        "gdrive": True,
                        "savedata_path": "/home/alice/saves",
                        "arguments": f"API_PASSWORD='{fake_password} tail-secret' --ok",
                        "pre_launch_args": "unmatched 'quote secret-cmd-999",
                        "exit_script": "/home/alice/a.sh Z:\\saves",
                        "envvar": {"API_TOKEN": "env-tok-secret", "DXVK_HUD": "1"},
                    }
                }
            ),
            encoding="utf-8",
        )
        config.PREFIXES_DATA.write_text(
            json.dumps(
                {
                    "main-pfx": {
                        "path": "/home/alice/prefixes/main-pfx",
                        "runner": "/home/alice/runners/proton",
                        "type": "proton",
                        "envvar": {"MY_SECRET_KEY": "pfx-sec-val", "LANG": "ja_JP.UTF-8"},
                    }
                }
            ),
            encoding="utf-8",
        )

        out = tmp_path / "diag.zip"
        build_diagnostics_zip(out, "SecretGameTitle")

        with zipfile.ZipFile(out, "r") as zf:
            names = zf.namelist()
            assert "system_info.json" in names
            assert "game_config.json" in names
            assert "prefix_config.json" in names
            assert len([n for n in names if n.startswith("app_logs/")]) == 3
            assert len([n for n in names if n.startswith("crash_logs/")]) == 1
            assert len([n for n in names if n.startswith("game_logs/")]) == 5
            for name in names:
                assert "SecretGameTitle" not in name
                assert "alice" not in name

            for name in names:
                text = zf.read(name).decode("utf-8")
                for forbidden in (
                    fake_token,
                    fake_password,
                    "tail-secret",
                    "secret-cmd-999",
                    "env-tok-secret",
                    "pfx-sec-val",
                    "secret-url-tok-4",
                    "dict-secret-5555",
                    "alice",
                ):
                    assert forbidden not in text, f"{name} 泄漏了 {forbidden}"

            game_log = zf.read("game_logs/run-01.log").decode("utf-8")
            assert "~\\Games\\g.exe" in game_log
            assert "users/<user>/AppData" in game_log
            assert "/run/media/<user>/disk" in game_log
            assert "C:\\windows\\system32" in game_log
            assert "/mnt/Alice/x" in game_log
            assert "/mnt/b/home/<user>/y" in game_log

            game_cfg = json.loads(zf.read("game_config.json").decode("utf-8"))
            assert "comment" not in game_cfg
            assert "my_rating" not in game_cfg
            assert "gdrive" not in game_cfg
            assert "savedata_path" not in game_cfg
            assert game_cfg["path"] == "~/Games/g.exe"
            assert game_cfg["exit_script"] == "~/a.sh Z:\\saves"
            assert game_cfg["pre_launch_args"] == "[REDACTED]"
            assert game_cfg["envvar"]["API_TOKEN"] == "[REDACTED]"
            assert game_cfg["envvar"]["DXVK_HUD"] == "1"

            pfx_cfg = json.loads(zf.read("prefix_config.json").decode("utf-8"))
            assert pfx_cfg["envvar"]["MY_SECRET_KEY"] == "[REDACTED]"
            assert pfx_cfg["envvar"]["LANG"] == "ja_JP.UTF-8"
    finally:
        clear_registered_secrets()


def test_broken_game_config_does_not_block_export(tmp_path, monkeypatch):
    _stub_system(monkeypatch)
    _seed_app_logs(1)
    config.GAMES_DATA.write_text(json.dumps({"Broken": {"gamescope": {"unknown_field": 1}}}), encoding="utf-8")
    out = tmp_path / "broken.zip"
    build_diagnostics_zip(out, "Broken")

    with zipfile.ZipFile(out) as zf:
        assert "app_logs/app-01.log" in zf.namelist()
        assert "error" in json.loads(zf.read("game_config.json"))


def test_build_diagnostics_zip_without_game_and_missing_logs(tmp_path, monkeypatch):
    _stub_system(monkeypatch)
    out = tmp_path / "no_game.zip"
    build_diagnostics_zip(out)

    with zipfile.ZipFile(out, "r") as zf:
        names = zf.namelist()
        assert names == ["system_info.json"]


def test_build_diagnostics_zip_failure_preserves_existing_file(tmp_path, monkeypatch):
    _stub_system(monkeypatch)
    target = tmp_path / "existing.zip"
    target.write_bytes(b"original-content")

    def _boom(*_a, **_kw):
        raise RuntimeError("zip failed")

    monkeypatch.setattr("services.diagnostics_service._write_json", _boom)
    with pytest.raises(RuntimeError, match="zip failed"):
        build_diagnostics_zip(target)

    assert target.read_bytes() == b"original-content"
    assert list(tmp_path.glob(".vnmanager-diag-*.zip")) == []


def test_diagnostics_worker_emits_succeeded(qapp, tmp_path, monkeypatch):
    _stub_system(monkeypatch)
    target = tmp_path / "worker.zip"
    worker = DiagnosticsWorker(target)
    results = []
    errors = []
    worker.succeeded.connect(results.append)
    worker.failed.connect(errors.append)
    worker.run()
    assert results == [str(target)]
    assert errors == []
    assert target.exists()

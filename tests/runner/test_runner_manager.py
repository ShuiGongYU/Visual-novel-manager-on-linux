import io
import os
import json
import tarfile
import threading
import urllib.error
import urllib.request

import pytest
from core import config
from core.runner_manager import (
    RunnerDownloadCancelled,
    RunnerFetchError,
    RunnerManagerInterface,
)
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE


class _FakeUrlResponse:
    def __init__(self, payload: bytes, status: int = 200, headers: dict | None = None):
        self._payload = payload
        self._stream = io.BytesIO(payload)
        self.status = status
        self._headers = headers or {}

    def read(self, size: int = -1):
        return self._stream.read(size)

    def info(self):
        return self._headers

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_fetch_json_success_and_error(monkeypatch):
    seen_timeouts = []

    def _ok(url, timeout=None):
        seen_timeouts.append(timeout)
        return _FakeUrlResponse(json.dumps([{"tag_name": "GE-Proton9-1"}]).encode("utf-8"), 200)

    monkeypatch.setattr(urllib.request, "urlopen", _ok)
    assert RunnerManagerInterface.fetch_json("https://example.invalid/releases") == [{"tag_name": "GE-Proton9-1"}]
    assert seen_timeouts == [15]

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeUrlResponse(b"{}", 404),
    )
    with pytest.raises(RunnerFetchError) as exc_404:
        RunnerManagerInterface.fetch_json("https://example.invalid/404")
    assert exc_404.value.kind == "http_error"
    assert exc_404.value.status_code == 404

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeUrlResponse(b"{}", 403),
    )
    with pytest.raises(RunnerFetchError) as exc_403:
        RunnerManagerInterface.fetch_json("https://example.invalid/403")
    assert exc_403.value.kind == "rate_limit"
    assert exc_403.value.status_code == 403

    def raise_http_429(url, timeout=None):
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", raise_http_429)
    with pytest.raises(RunnerFetchError) as exc_429:
        RunnerManagerInterface.fetch_json("https://example.invalid/429")
    assert exc_429.value.kind == "rate_limit"
    assert exc_429.value.status_code == 429

    def raise_url_error(url, timeout=None):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url_error)
    with pytest.raises(RunnerFetchError) as exc_net:
        RunnerManagerInterface.fetch_json("https://example.invalid/err")
    assert exc_net.value.kind == "network_error"

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeUrlResponse(b"not-json", 200),
    )
    with pytest.raises(RunnerFetchError) as exc_json:
        RunnerManagerInterface.fetch_json("https://example.invalid/bad-json")
    assert exc_json.value.kind == "invalid_json"


def test_download_file_creates_parent_checks_length_and_supports_cancel(tmp_path, monkeypatch):
    # 自动创建不存在的目标目录（如 Proton 目录）
    dest = tmp_path / "nested" / "proton" / "runner.tar.gz"
    payload = b"hello world"
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeUrlResponse(
            payload, 200, {"Content-Length": str(len(payload))}
        ),
    )
    assert RunnerManagerInterface.download_file("https://dl/ok", dest) is True
    assert dest.read_bytes() == payload

    # Content-Length 不匹配时报错并删除半成品
    bad_dest = tmp_path / "bad.tar.gz"
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeUrlResponse(payload, 200, {"Content-Length": "999"}),
    )
    with pytest.raises(RuntimeError, match="Incomplete download"):
        RunnerManagerInterface.download_file("https://dl/short", bad_dest)
    assert not bad_dest.exists()

    # cancel_event 取消后删除半成品
    cancel_dest = tmp_path / "cancel.tar.gz"
    cancel_event = threading.Event()
    cancel_event.set()
    with pytest.raises(RunnerDownloadCancelled):
        RunnerManagerInterface.download_file("https://dl/cancel", cancel_dest, cancel_event=cancel_event)
    assert not cancel_dest.exists()


def test_extract_tar_validates_runner_handles_cancel_and_preserves_existing(tmp_path, monkeypatch):
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    # 非法 runner 目录（无 wine/proton）应失败并清理临时目录与压缩包
    invalid_tar = tmp_path / "invalid.tar.gz"
    with tarfile.open(invalid_tar, "w:gz") as tar:
        info = tarfile.TarInfo("fake-runner/readme.txt")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    assert RunnerManagerInterface.extract_tar(invalid_tar, dest_dir, "fake", compression="gz") is False
    assert not (dest_dir / "fake-runner").exists()
    assert not invalid_tar.exists()
    assert list(dest_dir.glob(".extract-*")) == []

    # 取消解压时清理压缩包和临时目录
    cancel_tar = tmp_path / "cancel.tar.gz"
    with tarfile.open(cancel_tar, "w:gz") as tar:
        info = tarfile.TarInfo("wine-cancel/bin/wine")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    ev = threading.Event()
    ev.set()
    assert RunnerManagerInterface.extract_tar(cancel_tar, dest_dir, "cancel", compression="gz", cancel_event=ev) is False
    assert not cancel_tar.exists()
    assert list(dest_dir.glob(".extract-*")) == []

    # 目标已存在时，若新目录移入失败应还原原有可用运行器
    existing = dest_dir / "wine-10"
    (existing / "bin").mkdir(parents=True)
    (existing / "bin" / "wine").write_bytes(b"old")

    replace_tar = tmp_path / "replace.tar.gz"
    with tarfile.open(replace_tar, "w:gz") as tar:
        info = tarfile.TarInfo("wine-10/bin/wine")
        info.size = 3
        tar.addfile(info, io.BytesIO(b"new"))

    real_replace = os.replace
    call_count = {"n": 0}

    def _fail_second_replace(src, dst):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise OSError("replace failed")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _fail_second_replace)
    assert RunnerManagerInterface.extract_tar(replace_tar, dest_dir, "10", compression="gz") is False
    assert (existing / "bin" / "wine").read_bytes() == b"old"
    assert list(dest_dir.glob(".backup-*")) == []
    assert list(dest_dir.glob(".extract-*")) == []


def test_is_runner_valid_recognizes_wine_and_proton_layouts(tmp_path):
    wine_dir = tmp_path / "wine-10"
    (wine_dir / "bin").mkdir(parents=True)
    (wine_dir / "bin" / "wine").touch()
    assert RunnerManagerInterface.is_runner_valid(wine_dir) is True

    proton_bin_dir = tmp_path / "proton-bin"
    (proton_bin_dir / "files" / "bin").mkdir(parents=True)
    (proton_bin_dir / "files" / "bin" / "wine").touch()
    assert RunnerManagerInterface.is_runner_valid(proton_bin_dir) is True

    proton_script_dir = tmp_path / "proton-script"
    proton_script_dir.mkdir()
    (proton_script_dir / "proton").touch()
    assert RunnerManagerInterface.is_runner_valid(proton_script_dir) is True

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert RunnerManagerInterface.is_runner_valid(empty_dir) is False
    assert RunnerManagerInterface.is_runner_valid(tmp_path / "missing") is False


def test_delete_runner_removes_directory_or_returns_false(tmp_path):
    runners_dir = tmp_path / "runners"
    target = runners_dir / "wine-10"
    target.mkdir(parents=True)
    (target / "marker").write_text("x", encoding="utf-8")

    assert RunnerManagerInterface.delete_runner(runners_dir, "wine-10") is True
    assert not target.exists()
    assert RunnerManagerInterface.delete_runner(runners_dir, "wine-10") is False


def test_natural_sort_key_and_get_all_installed_runners():
    items = [("wine-2.0", "/2"), ("wine-10.0", "/10"), ("wine-9.0", "/9")]
    items.sort(key=RunnerManagerInterface._natural_sort_key, reverse=True)
    assert [name for name, _ in items] == ["wine-10.0", "wine-9.0", "wine-2.0"]

    for name in ("wine-2.0", "wine-10.0"):
        d = config.WINE_RUNNERS_DIR / name / "bin"
        d.mkdir(parents=True)
        (d / "wine").touch()
    p = config.PROTON_RUNNERS_DIR / "GE-Proton9-20"
    p.mkdir(parents=True)
    (p / "proton").touch()
    hidden = config.WINE_RUNNERS_DIR / ".extract-tmp" / "bin"
    hidden.mkdir(parents=True)
    (hidden / "wine").touch()

    installed = RunnerManagerInterface.get_all_installed_runners()
    assert list(installed.keys()) == ["wine-10.0", "wine-2.0", "GE-Proton9-20"]


def test_extract_tar_extracts_real_archive_and_deletes_tarball(tmp_path):
    tar_path = tmp_path / "sample.tar.gz"
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    with tarfile.open(tar_path, "w:gz") as tar:
        payload = b"#!/bin/sh\necho wine\n"
        info = tarfile.TarInfo("wine-test/bin/wine")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    assert RunnerManagerInterface.extract_tar(tar_path, dest_dir, "test", compression="gz") is True
    assert (dest_dir / "wine-test" / "bin" / "wine").read_bytes() == b"#!/bin/sh\necho wine\n"
    assert not tar_path.exists()

    bad_tar = tmp_path / "bad.tar.gz"
    bad_tar.write_bytes(b"not a tar")
    assert RunnerManagerInterface.extract_tar(bad_tar, dest_dir, "bad", compression="gz") is False


def test_extract_tar_rejects_path_traversal_and_keeps_exec_bit(tmp_path):
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    evil_tar = tmp_path / "evil.tar.gz"
    with tarfile.open(evil_tar, "w:gz") as tar:
        info = tarfile.TarInfo("../escaped.txt")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    assert RunnerManagerInterface.extract_tar(evil_tar, dest_dir, "evil", compression="gz") is False
    assert not (tmp_path / "escaped.txt").exists()

    # runner 内可执行文件解压后必须保留执行权限
    good_tar = tmp_path / "good.tar.gz"
    with tarfile.open(good_tar, "w:gz") as tar:
        info = tarfile.TarInfo("runner/bin/wine")
        info.size = 1
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(b"x"))
    assert RunnerManagerInterface.extract_tar(good_tar, dest_dir, "good", compression="gz") is True
    assert os.access(dest_dir / "runner" / "bin" / "wine", os.X_OK)


def test_protonge_releases_and_download_resolution(monkeypatch):
    mgr = RunnerManagerProtonGE()
    monkeypatch.setattr(
        RunnerManagerInterface,
        "fetch_json",
        lambda url: [{"tag_name": "GE-Proton10-4"}, {"tag_name": "GE-Proton9-20"}],
    )
    assert mgr.get_runner_all_releases() == [{"tag": "GE-Proton10-4"}, {"tag": "GE-Proton9-20"}]

    # 优先匹配 -x86_64.tar.gz
    monkeypatch.setattr(
        RunnerManagerInterface,
        "fetch_json",
        lambda url: {
            "assets": [
                {"name": "GE-Proton10-4-x86_64.tar.gz", "browser_download_url": "https://dl/x86_64.tar.gz"},
                {"name": "GE-Proton10-4.tar.gz", "browser_download_url": "https://dl/legacy.tar.gz"},
            ]
        },
    )
    downloaded = []
    monkeypatch.setattr(
        RunnerManagerInterface,
        "download_file",
        lambda url, dest, progress_callback=None, cancel_event=None: downloaded.append((url, dest)) or True,
    )
    dest = mgr.get_runner_download({"tag": "GE-Proton10-4"})
    assert dest == config.PROTON_RUNNERS_DIR / "GE-Proton10-4-x86_64.tar.gz"
    assert downloaded[0][0] == "https://dl/x86_64.tar.gz"

    # 缺少可用资产时抛 ValueError
    monkeypatch.setattr(RunnerManagerInterface, "fetch_json", lambda url: {"assets": []})
    with pytest.raises(ValueError, match="tar.gz"):
        mgr.get_runner_download({"tag": "GE-Proton10-4"})


def test_kron4ek_releases_filtering_and_download(monkeypatch):
    mgr = RunnerManagerKron4ek()
    monkeypatch.setattr(
        RunnerManagerInterface,
        "fetch_json",
        staticmethod(lambda url: [
            {
                "tag_name": "10.1",
                "assets": [
                    {"name": "wine-10.1-amd64.tar.xz"},
                    {"name": "wine-10.1-amd64-wow64.tar.xz"},
                ],
            },
            {
                "tag_name": "proton-10.0",
                "assets": [{"name": "proton-10.0-amd64.tar.xz"}],
            },
            {
                "tag_name": "9.0-src-only",
                "assets": [{"name": "source.tar.gz"}],
            },
        ]),
    )
    releases = mgr.get_runner_all_releases()
    assert releases == [{
        "tag": "10.1",
        "has_amd64": True,
        "has_wow64": True,
        "published_at": "",
        "amd64_size": 0,
        "wow64_size": 0,
    }]

    with pytest.raises(ValueError, match="Architecture"):
        mgr.get_runner_download({"tag": "10.1", "has_amd64": False, "has_wow64": True}, arch="amd64")

    monkeypatch.setattr(
        RunnerManagerInterface,
        "fetch_json",
        staticmethod(lambda url: {
            "assets": [
                {"name": "wine-10.1-amd64-wow64.tar.xz", "browser_download_url": "https://dl/wow64.tar.xz"}
            ]
        }),
    )
    monkeypatch.setattr(
        RunnerManagerInterface,
        "download_file",
        staticmethod(lambda url, dest, progress_callback=None, cancel_event=None: True),
    )
    dest = mgr.get_runner_download({"tag": "10.1", "has_amd64": True, "has_wow64": True}, arch="wow64")
    assert dest == config.WINE_RUNNERS_DIR / "wine-10.1-amd64-wow64.tar.xz"


def test_extract_tar_keeps_backup_when_restore_also_fails(tmp_path, monkeypatch):
    existing = tmp_path / "wine-10"
    (existing / "bin").mkdir(parents=True)
    (existing / "bin" / "wine").write_bytes(b"old")

    archive = tmp_path / "replace.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("wine-10/bin/wine")
        info.size = 3
        tar.addfile(info, io.BytesIO(b"new"))

    real_replace = os.replace
    calls = []

    def _fail_after_first(src, dst):
        calls.append(dst)
        if len(calls) > 1:
            raise OSError("replace failed")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _fail_after_first)
    assert RunnerManagerInterface.extract_tar(archive, tmp_path, "10") is False
    backups = list(tmp_path.glob(".backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "bin" / "wine").read_bytes() == b"old"

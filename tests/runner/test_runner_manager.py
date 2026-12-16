import io
import os
import json
import tarfile
import urllib.error
import urllib.request

import pytest
from core import config
from core.runner_manager import RunnerManagerInterface
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE


class _FakeUrlResponse:
    def __init__(self, payload: bytes, status: int = 200):
        self._payload = payload
        self.status = status

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_fetch_json_success_and_error(monkeypatch):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url: _FakeUrlResponse(json.dumps([{"tag_name": "GE-Proton9-1"}]).encode("utf-8"), 200),
    )
    assert RunnerManagerInterface.fetch_json("https://example.invalid/releases") == [{"tag_name": "GE-Proton9-1"}]

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda url: _FakeUrlResponse(b"{}", 404),
    )
    assert RunnerManagerInterface.fetch_json("https://example.invalid/404") is None

    def raise_url_error(url):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url_error)
    assert RunnerManagerInterface.fetch_json("https://example.invalid/err") is None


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


def test_get_local_runners_formats_prefix_usage_and_ignores_invalid(tmp_path):
    runners_dir = tmp_path / "runners"
    (runners_dir / "wine-9.0" / "bin").mkdir(parents=True)
    (runners_dir / "wine-9.0" / "bin" / "wine").touch()
    (runners_dir / "wine-10.0" / "bin").mkdir(parents=True)
    (runners_dir / "wine-10.0" / "bin" / "wine").touch()
    (runners_dir / "not-a-runner").mkdir(parents=True)

    prefixes_data = {
        "p1": {"runner": str(runners_dir / "wine-10.0")},
        "p2": {"runner": str(runners_dir / "wine-10.0")},
    }
    result = RunnerManagerInterface.get_local_runners(runners_dir, prefixes_data)
    assert result == ["wine-9.0", "wine-10.0 (p1, p2)"]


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
        lambda url, dest, progress_callback=None: downloaded.append((url, dest)) or True,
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
    assert releases == [{"tag": "10.1", "has_amd64": True, "has_wow64": True}]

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
        staticmethod(lambda url, dest, progress_callback=None: True),
    )
    dest = mgr.get_runner_download({"tag": "10.1", "has_amd64": True, "has_wow64": True}, arch="wow64")
    assert dest == config.WINE_RUNNERS_DIR / "wine-10.1-amd64-wow64.tar.xz"

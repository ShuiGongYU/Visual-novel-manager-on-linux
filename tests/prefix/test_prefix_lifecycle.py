import io
import json
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

import pytest
import requests

from core import config
from core.model.prefix import Prefix
from core.prefix_backup import BACKUP_TYPE_AUTO, list_backups
from core.prefix_manager import DXVK_DLLS, PrefixManager
from core.prefix_runtime import is_prefix_busy, prefix_busy
from services.prefix_service import PrefixService, _run_cancellable_command


def _make_wine_runner(base: Path, name: str, *, lib_dir: str = "lib") -> Path:
    runner = base / name
    (runner / "bin").mkdir(parents=True, exist_ok=True)
    (runner / "bin" / "wine").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    x64 = runner / lib_dir / "wine" / "x86_64-windows"
    x32 = runner / "lib" / "wine" / "i386-windows"
    x64.mkdir(parents=True, exist_ok=True)
    x32.mkdir(parents=True, exist_ok=True)
    for dll in DXVK_DLLS:
        (x64 / dll).write_bytes(b"wine-builtin-x64")
        (x32 / dll).write_bytes(b"wine-builtin-x32")
    return runner


def test_prefix_model_loads_legacy_config_without_dxvk():
    p = Prefix.from_dict(
        "legacy",
        {"path": "/tmp/p", "runner": "/r", "type": "wine", "unknown_extra": 123},
    )
    assert p.dxvk == ""


def test_detect_dxvk_status_and_install_32bit_and_uninstall(tmp_path, monkeypatch):
    runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-10.0-amd64", lib_dir="lib64")
    pfx = config.PREFIXES_DIR / "w32"
    sys32 = pfx / "drive_c" / "windows" / "system32"
    sys32.mkdir(parents=True)

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "w32": {
                    "name": "w32",
                    "path": str(pfx),
                    "runner": str(runner),
                    "type": "wine",
                    "threetwop": True,
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.prefix_manager.is_prefix_running", lambda path: False)

    pm = PrefixManager("w32")
    assert pm.detect_dxvk_status() == {"status": "not_installed", "version": ""}

    # 保守检测：含 dxvk 特征字节时显示未知版本而不猜测版本号
    (sys32 / "d3d11.dll").write_bytes(b"binary-DXVK-marker")
    assert pm.detect_dxvk_status() == {"status": "unknown", "version": ""}

    # 32 位容器安装：x32 DLL 应写入 system32，并记录版本号
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for dll in DXVK_DLLS:
            payload = b"dxvk-x32-" + dll.encode()
            info = tarfile.TarInfo(f"dxvk-2.5/x32/{dll}")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    buf.seek(0)

    class _Resp:
        def __init__(self, json_data=None, raw=None):
            self._json = json_data
            self.raw = raw

        def raise_for_status(self):
            pass

        def json(self):
            return self._json

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kw: _Resp(
            json_data={
                "tag_name": "v2.5",
                "assets": [{"name": "dxvk-2.5.tar.gz", "browser_download_url": "https://dl/dxvk.tar.gz"}],
            }
        )
        if url == pm.DXVK_API_URL
        else (buf.seek(0) or _Resp(raw=buf)),
    )

    pm.install_dxvk()
    assert (sys32 / "d3d11.dll").read_bytes() == b"dxvk-x32-d3d11.dll"
    assert PrefixManager.get_prefix_info("w32")["dxvk"] == "v2.5"
    assert pm.detect_dxvk_status() == {"status": "installed", "version": "v2.5"}

    # 卸载前若缺少任一 builtin DLL，必须整体报错且不破坏现有 DLL
    missing_dll = runner / "lib" / "wine" / "i386-windows" / "dxgi.dll"
    saved_bytes = missing_dll.read_bytes()
    missing_dll.unlink()
    with pytest.raises(RuntimeError, match="Missing built-in DLL"):
        pm.uninstall_dxvk()
    assert (sys32 / "d3d11.dll").read_bytes() == b"dxvk-x32-d3d11.dll"
    missing_dll.write_bytes(saved_bytes)

    # 补齐后卸载成功，恢复 Wine 自带 DLL 并清空 dxvk 字段
    pm.uninstall_dxvk()
    assert (sys32 / "d3d11.dll").read_bytes() == b"wine-builtin-x32"
    assert PrefixManager.get_prefix_info("w32")["dxvk"] == ""


def test_change_runner_success_failure_rollback_and_busy_duration(tmp_path, monkeypatch):
    old_runner = config.WINE_RUNNERS_DIR / "wine-9.0-amd64"  # 模拟原运行器已丢失
    new_runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-10.0-amd64")
    pfx = config.PREFIXES_DIR / "sw-p"
    (pfx / "drive_c").mkdir(parents=True)
    (pfx / "drive_c" / "state.txt").write_text("before", encoding="utf-8")

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "sw-p": {
                    "name": "sw-p",
                    "path": str(pfx),
                    "runner": str(old_runner),
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)
    monkeypatch.setattr("services.prefix_service.is_prefix_running", lambda path: False)

    # 1) wineboot 失败时从自动备份恢复，元数据保持原运行器，且还原期间仍保持占用
    pm = PrefixManager("sw-p")
    busy_during_restore = []
    real_restore = __import__("core.prefix_backup", fromlist=["restore_backup"]).restore_backup

    def _spy_restore(*args, **kwargs):
        busy_during_restore.append(is_prefix_busy(pfx))
        return real_restore(*args, **kwargs)

    monkeypatch.setattr("services.prefix_service.core_restore_backup", _spy_restore)

    def _fail_cmd(cmd, env, cancel_event=None, log=None):
        (pfx / "drive_c" / "state.txt").write_text("broken", encoding="utf-8")
        raise RuntimeError("wineboot crashed")

    monkeypatch.setattr("services.prefix_service._run_cancellable_command", _fail_cmd)
    with pytest.raises(RuntimeError, match="wineboot crashed"):
        PrefixService.change_runner_task(pm, new_runner)
    assert busy_during_restore == [True]
    assert is_prefix_busy(pfx) is False
    assert (pfx / "drive_c" / "state.txt").read_text(encoding="utf-8") == "before"
    assert PrefixManager.get_prefix_info("sw-p")["runner"] == str(old_runner)

    # 2) 成功更换运行器，保留最近一个 auto 备份
    monkeypatch.setattr("services.prefix_service._run_cancellable_command", lambda *a, **kw: None)
    PrefixService.change_runner_task(pm, new_runner)
    assert PrefixManager.get_prefix_info("sw-p")["runner"] == str(new_runner)
    backups = list_backups(pfx)
    assert len(backups) == 1
    assert backups[0]["type"] == BACKUP_TYPE_AUTO


def test_plan_edit_uses_lazy_task_when_runner_changes_with_options(tmp_path, monkeypatch):
    old_runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-9.0-amd64")
    new_runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-10.0-amd64")
    pfx = config.PREFIXES_DIR / "lazy-p"
    pfx.mkdir(parents=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "lazy-p": {
                    "name": "lazy-p",
                    "path": str(pfx),
                    "runner": str(old_runner),
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("services.prefix_service.is_prefix_running", lambda path: False)

    class _FakeQueue:
        def __init__(self):
            self.tasks = []
            self.lazy = []

        def add_task(self, cmd, env, desc, on_finished_callback=None):
            self.tasks.append(desc)

        def add_lazy_task(self, builder, desc=""):
            self.lazy.append(desc)

    q = _FakeQueue()
    pm = PrefixManager("lazy-p")
    assert PrefixService.plan_edit(
        pm,
        {"name": "lazy-p", "runner_path": str(new_runner), "dpi": True},
        q,
    ) is True
    assert len(q.tasks) == 1
    assert len(q.lazy) == 1


def _register_prefix(name: str, runner: str = "/r") -> Path:
    pfx = config.PREFIXES_DIR / name
    pfx.mkdir(parents=True, exist_ok=True)
    data = PrefixManager.get_prefix_json()
    data[name] = {"name": name, "path": str(pfx), "runner": runner, "type": "wine"}
    config.PREFIXES_DATA.write_text(json.dumps(data), encoding="utf-8")
    return pfx


def test_busy_prefix_rejects_delete_rename_and_tools():
    pfx = _register_prefix("busy-p")
    pm = PrefixManager("busy-p")
    with prefix_busy(pfx, reason="restore"):
        with pytest.raises(RuntimeError, match="busy"):
            pm.delete_prefix()
        with pytest.raises(RuntimeError, match="busy"):
            PrefixService.delete("busy-p")
        assert pm.rename_prefix("other") is False
        with pytest.raises(RuntimeError, match="busy"):
            PrefixService.run_tool("busy-p", "regedit")
        with pytest.raises(RuntimeError, match="busy"):
            PrefixService.plan_edit(pm, {"name": "busy-p"}, None)
    assert pfx.is_dir()
    assert PrefixManager.get_prefix_info("busy-p") is not None


@pytest.mark.parametrize("name", ["../escape", ".backups", "a/b", ""])
def test_unsafe_prefix_names_are_rejected(name):
    pfx = _register_prefix("safe-p")
    with pytest.raises(ValueError):
        PrefixService.enqueue_clone("safe-p", name, None)
    with pytest.raises(ValueError):
        PrefixService.plan_create({"name": name, "runner_path": "/r"}, None)
    assert PrefixManager("safe-p").rename_prefix(name) is False
    assert pfx.is_dir()


def test_cancellable_command_drains_large_output_and_stops_on_cancel():
    lines = []
    _run_cancellable_command(
        [sys.executable, "-c", "for _ in range(3000): print('y' * 99)"],
        {},
        log=lines.append,
    )
    assert lines and set(lines) == {"y" * 99}
    with pytest.raises(RuntimeError, match="boom"):
        _run_cancellable_command([sys.executable, "-c", "print('boom'); raise SystemExit(3)"], {})

    event = threading.Event()
    event.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        _run_cancellable_command([sys.executable, "-c", "import time; time.sleep(30)"], {}, cancel_event=event)


def test_change_runner_clears_leftover_processes_before_restore(monkeypatch):
    new_runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-10.0-amd64")
    pfx = _register_prefix("left-p", str(config.WINE_RUNNERS_DIR / "wine-9.0-amd64"))
    (pfx / "state.txt").write_text("before", encoding="utf-8")
    leftovers = []

    def _fail_with_leftover(cmd, env, cancel_event=None, log=None):
        (pfx / "state.txt").write_text("broken", encoding="utf-8")
        leftovers.append(
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], env={"WINEPREFIX": str(pfx)})
        )
        raise RuntimeError("wineboot crashed")

    monkeypatch.setattr("services.prefix_service._run_cancellable_command", _fail_with_leftover)
    try:
        with pytest.raises(RuntimeError, match="wineboot crashed"):
            PrefixService.change_runner_task(PrefixManager("left-p"), new_runner)
        assert leftovers[0].wait(timeout=5) != 0
        assert (pfx / "state.txt").read_text(encoding="utf-8") == "before"
    finally:
        for proc in leftovers:
            proc.kill()
            proc.wait()


def test_uninstall_dxvk_does_not_write_through_symlink(tmp_path):
    runner = _make_wine_runner(config.WINE_RUNNERS_DIR, "wine-10.0-amd64")
    pfx = _register_prefix("link-p", str(runner))
    sys32 = pfx / "drive_c" / "windows" / "system32"
    sys32.mkdir(parents=True)
    outside = tmp_path / "outside.dll"
    outside.write_bytes(b"keep")
    (sys32 / "d3d11.dll").symlink_to(outside)

    PrefixManager("link-p").uninstall_dxvk()
    assert outside.read_bytes() == b"keep"
    assert (sys32 / "d3d11.dll").read_bytes() == b"wine-builtin-x64"

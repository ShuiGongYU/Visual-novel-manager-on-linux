import json
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from core import config
from core.prefix_backup import create_backup
from viewmodels.console_vm import ConsoleSession
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def test_prefixes_vm_runner_missing_and_async_backups(qapp, tmp_path, monkeypatch):
    valid_wine = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    (valid_wine / "bin").mkdir(parents=True)
    (valid_wine / "bin" / "wine").touch()

    pfx_ok = config.PREFIXES_DIR / "ok-p"
    (pfx_ok / "drive_c").mkdir(parents=True)
    pfx_bad = config.PREFIXES_DIR / "bad-p"
    pfx_bad.mkdir(parents=True)

    meta_ok = {"name": "ok-p", "path": str(pfx_ok), "runner": str(valid_wine), "type": "wine", "dxvk": "v2.5"}
    meta_bad = {"name": "bad-p", "path": str(pfx_bad), "runner": str(config.WINE_RUNNERS_DIR / "gone"), "type": "wine"}
    config.PREFIXES_DATA.write_text(json.dumps({"ok-p": meta_ok, "bad-p": meta_bad}), encoding="utf-8")

    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)
    create_backup("ok-p", pfx_ok, meta_ok)

    vm = PrefixesViewModel(console=ConsoleSession())
    by_name = {item["name"]: item for item in vm._all_items}
    assert by_name["ok-p"]["runnerMissing"] is False
    assert by_name["bad-p"]["runnerMissing"] is True

    vm.select("ok-p")
    assert _wait_until(lambda: vm.backups.loading is False and vm.backups.count == 1)
    idx = vm.backups.index(0, 0)
    assert vm.backups.data(idx, vm.backups.BackupTypeRole) == "manual"


def test_prefix_editor_filters_runners_shows_missing_and_warns_downgrade(qapp):
    w9_amd64 = config.WINE_RUNNERS_DIR / "wine-9.0-amd64"
    w10_amd64 = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    w10_wow64 = config.WINE_RUNNERS_DIR / "wine-10.0-amd64-wow64"
    proton = config.PROTON_RUNNERS_DIR / "GE-Proton10-1"
    for d in (w9_amd64, w10_amd64, w10_wow64):
        (d / "bin").mkdir(parents=True)
        (d / "bin" / "wine").touch()
    proton.mkdir(parents=True)
    (proton / "proton").touch()

    pfx_32 = config.PREFIXES_DIR / "w32"
    pfx_32.mkdir(parents=True)
    pfx_miss = config.PREFIXES_DIR / "miss"
    pfx_miss.mkdir(parents=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "w32": {
                    "name": "w32",
                    "path": str(pfx_32),
                    "runner": str(w10_amd64),
                    "type": "wine",
                    "threetwop": True,
                },
                "miss": {
                    "name": "miss",
                    "path": str(pfx_miss),
                    "runner": str(config.PROTON_RUNNERS_DIR / "GE-Proton9-1"),
                    "type": "proton",
                },
            }
        ),
        encoding="utf-8",
    )

    editor = PrefixEditorModel(console=ConsoleSession())
    editor.openEdit("w32")
    # 32 位容器排除 wow64 和 proton
    assert editor.runnerOptions == ["wine-10.0-amd64", "wine-9.0-amd64"]
    assert editor.runnerDowngradeWarning == ""
    editor.runnerIndex = 1
    assert "9.0" in editor.runnerDowngradeWarning
    assert editor.get_data()["runner_path"] == str(w9_amd64)

    # 已丢失运行器仍显示并标注 missing
    editor.openEdit("miss")
    assert len(editor.runnerOptions) == 2
    assert "GE-Proton9-1" in editor.runnerOptions[0]
    assert "GE-Proton10-1" in editor.runnerOptions[1]

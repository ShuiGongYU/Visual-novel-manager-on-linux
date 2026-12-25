import time
import zipfile

from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from app import QML_DIR
from viewmodels.diagnostics_vm import DiagnosticsModel


def _wait_until(predicate, timeout_ms: int = 5000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_diagnostics_vm_items_and_export(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "services.diagnostics_service.SystemUtils.get_system_info",
        staticmethod(lambda: {"os": "TestLinux"}),
    )
    monkeypatch.setattr(
        "services.diagnostics_service.SystemUtils.get_software_support",
        staticmethod(lambda: {"vulkan_support": True}),
    )

    vm = DiagnosticsModel()
    toasts = []
    vm.toastRequested.connect(lambda msg, kind: toasts.append((msg, kind)))

    vm.openForApp()
    assert vm.dialogOpen is True
    assert [it["id"] for it in vm.items] == ["system_info", "app_logs", "crash_logs"]

    saved_urls = []
    vm.saveDialogRequested.connect(saved_urls.append)
    vm.confirmExport()
    assert vm.dialogOpen is False
    assert saved_urls and saved_urls[0].endswith(".zip")
    assert "vn-manager-diagnostics-" in saved_urls[0]

    # 带游戏时包含额外 3 项
    vm.openForGame("CLANNAD")
    assert [it["id"] for it in vm.items] == [
        "system_info",
        "app_logs",
        "crash_logs",
        "game_logs",
        "game_config",
        "prefix_config",
    ]
    vm.closeDialog()

    out_zip = tmp_path / "diag.zip"
    vm.exportTo(out_zip.as_uri())
    assert _wait_until(lambda: vm.busy is False)
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip) as zf:
        assert "system_info.json" in zf.namelist()
    assert toasts and toasts[-1][1] == "success"


def test_qml_diagnostics_entries_and_dialog(qapp, qml_create, shell_fakes):
    diag: DiagnosticsModel = shell_fakes["diagnostics"]
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)

    # 设置页入口
    shell_fakes["nav"].activate("settings")
    assert _wait_until(lambda: main_win.findChild(QObject, "exportDiagnosticsButton") is not None)
    btn = main_win.findChild(QObject, "exportDiagnosticsButton")
    QMetaObject.invokeMethod(btn, "click")
    assert _wait_until(lambda: diag.dialogOpen is True and diag.gameName == "")

    dialog = main_win.findChild(QObject, "diagnosticsDialog")
    assert _wait_until(lambda: dialog is not None and dialog.property("opened") is True)
    cancel_btn = main_win.findChild(QObject, "diagnosticsCancelButton")
    QMetaObject.invokeMethod(cancel_btn, "click")
    assert _wait_until(lambda: diag.dialogOpen is False)

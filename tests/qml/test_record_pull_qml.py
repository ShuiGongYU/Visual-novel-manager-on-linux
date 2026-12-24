from __future__ import annotations

import time

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core.accounts import credentials
from core.settings_manager import SettingsManager


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_filter_popover_four_items_and_enabled_states(qapp, qml_engine, qml_create, shell_fakes):
    from core import config
    from services.settings_service import SettingsService

    settings = SettingsManager()
    credentials.clear_vndb_account(settings)
    credentials.clear_bangumi_oauth_account(settings)
    SettingsService.write(settings, f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}", "")
    shell_fakes["accounts"].refresh()

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)

    btn_meta_vndb = win.findChild(QObject, "popoverCompleteVndbButton")
    btn_meta_bgm = win.findChild(QObject, "popoverCompleteBangumiButton")
    btn_pull_vndb = win.findChild(QObject, "popoverPullVndbButton")
    btn_pull_bgm = win.findChild(QObject, "popoverPullBangumiButton")
    assert all(b is not None for b in (btn_meta_vndb, btn_meta_bgm, btn_pull_vndb, btn_pull_bgm))
    assert win.findChild(QObject, "popoverFillDevelopersButton") is None

    # 未登录时拉取菜单项置灰
    assert _wait_until(lambda: btn_pull_vndb.property("enabled") is False)
    assert _wait_until(lambda: btn_pull_bgm.property("enabled") is False)


def test_record_pull_dialog_large_list_and_escape_cancels(qapp, qml_engine, qml_create, shell_fakes):
    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    pull_vm = shell_fakes["record_pull"]

    items = [
        {
            "gameName": f"Visual Novel {i}",
            "platform": "Bangumi" if i % 2 == 0 else "VNDB",
            "changes": [{"field": "Status", "localText": "Playing", "remoteText": "Completed"}],
        }
        for i in range(119)
    ]
    pull_vm._prompt_items = items
    pull_vm._prompt_visible = True
    pull_vm.changed.emit()

    dlg = win.findChild(QObject, "recordPullDialog")
    assert dlg is not None
    assert _wait_until(lambda: dlg.property("opened") is True)
    summary = win.findChild(QObject, "recordPullSummaryText")
    assert "119" in summary.property("text")

    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert _wait_until(lambda: pull_vm.promptVisible is False)
    assert _wait_until(lambda: dlg.property("visible") is False)

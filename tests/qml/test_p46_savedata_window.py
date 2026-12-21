import json
import time

from PySide6.QtCore import Q_ARG, QMetaObject, QObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _find_item(root, object_name):
    stack = [root]
    while stack:
        item = stack.pop()
        if item.objectName() == object_name:
            return item
        stack.extend(item.childItems())
    return None


def _find_all(root, object_name):
    found, stack = [], [root]
    while stack:
        item = stack.pop()
        if item.objectName() == object_name:
            found.append(item)
        stack.extend(item.childItems())
    return found


def _savedata_windows():
    return [
        w for w in QGuiApplication.topLevelWindows()
        if isinstance(w, QQuickWindow) and w.objectName() == "savedataWindow"
    ]


def _seed_games(tmp_path):
    prefix = tmp_path / "pfx"
    prefix.mkdir()
    config.PREFIXES_DATA.write_text(
        json.dumps({"pfx": {"name": "pfx", "type": "wine", "path": str(prefix), "runner": ""}}),
        encoding="utf-8",
    )
    save_dir = prefix / "drive_c" / "users" / "steamuser" / "Documents" / "Alpha"
    save_dir.mkdir(parents=True)
    GameManager.add_game(str(tmp_path / "alpha.exe"), "Alpha", "pfx", "v1")
    GameManager.add_game(str(tmp_path / "beta.exe"), "Beta", "pfx", "v2")
    GameManager.update_game(
        "Alpha",
        {
            "savedata": {
                "version": 1,
                "mode": "folders",
                "folders": [{"path": str(save_dir), "excluded": [], "source_id": "primary"}],
                "file_groups": [],
            },
            "last_played": "2026-12-16 10:00:00",
        },
    )
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})


def _open_savedata_page(qml_create, management):
    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    management.requestWindow()
    assert _wait_until(lambda: win.property("_subRoute") == "savedata")
    page = win.findChild(QObject, "savedataPage")
    assert page is not None
    return win, page


def test_savedata_window_table_cells_dialogs_and_sync_state(
    qapp, qml_engine, qml_create, shell_fakes, tmp_path
):
    _seed_games(tmp_path)
    management = shell_fakes["savedata_management"]
    management.refresh()
    management.filterText = ""

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win, page = _open_savedata_page(qml_create, management)

        table = page.findChild(QObject, "savedataTable")
        assert table is not None
        assert _wait_until(lambda: _find_item(table, "configureSavedataButton") is not None)
        # 两行游戏各自带配置按钮与 gdrive 开关
        assert _wait_until(lambda: len(_find_all(table, "gdriveSyncSwitch")) == 2)

        # 打开配置面板并把结果写回
        QMetaObject.invokeMethod(page, "_openConfigure", Q_ARG("QVariant", "Beta"))
        sheet = page.findChild(QObject, "savedataConfigSheet")
        assert _wait_until(lambda: sheet.property("opened") is True)
        target = tmp_path / "beta_saves"
        target.mkdir()
        sheet.addFolderPath(str(target))
        QMetaObject.invokeMethod(sheet.findChild(QObject, "saveSavedataConfigButton"), "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert GameManager.get_game("Beta").savedata_path == str(target)

        # Gdrive 开关写回游戏数据
        QMetaObject.invokeMethod(_find_all(table, "gdriveSyncSwitch")[0], "click")
        assert _wait_until(lambda: any(g.gdrive for g in GameManager.list_games().values()))

        # 复制到 prefix 面板：选择目标后确认并关闭
        QMetaObject.invokeMethod(page, "_openCopy", Q_ARG("QVariant", "Alpha"), Q_ARG("QVariant", "pfx"))
        copy_sheet = page.findChild(QObject, "copyToPrefixSheet")
        assert _wait_until(lambda: copy_sheet.property("opened") is True)
        assert page.findChild(QObject, "copyPrefixCombo").property("currentText") == "pfx"
        QMetaObject.invokeMethod(copy_sheet.findChild(QObject, "copyToPrefixConfirmButton"), "click")
        assert _wait_until(lambda: copy_sheet.property("opened") is False)

        # 覆盖确认与冲突框
        overwrite = page.findChild(QObject, "overwriteSavedataDialog")
        management.confirmOverwrite.emit("Alpha", "pfx")
        assert _wait_until(lambda: overwrite.property("opened") is True)
        QMetaObject.invokeMethod(overwrite.findChild(QObject, "confirmCancelButton"), "click")
        assert _wait_until(lambda: overwrite.property("opened") is False)

        conflict = page.findChild(QObject, "savedataConflictDialog")
        answers = []
        conflict.answered.connect(lambda rid, res: answers.append((rid, res)))
        management.conflictPrompt.emit("req1", "Alpha", [{"rel_path": "a.sav", "local_mtime": 1, "remote_mtime": 2}])
        assert _wait_until(lambda: conflict.property("opened") is True)
        assert "Alpha" in conflict.property("body")
        assert "a.sav" in conflict.property("body")
        conflict.close()
        assert _wait_until(lambda: conflict.property("opened") is False)

        # 同步中显示步骤文字并禁用 Sync Now
        management._set_busy(True)
        management._set_sync_text("Syncing save data with Google Drive...")
        sync_text = page.findChild(QObject, "savedataSyncText")
        assert _wait_until(lambda: sync_text.property("text") == "Syncing save data with Google Drive...")
        assert all(btn.property("enabled") is False for btn in _find_all(table, "syncNowButton"))
        management._set_busy(False)
        management._set_sync_text("")

        # 顶栏搜索框驱动筛选
        search = win.findChild(QObject, "searchField")
        assert search.property("visible") is True
        search.setProperty("text", "alp")
        assert _wait_until(lambda: [r["name"] for r in management.rows] == ["Alpha"])
        search.setProperty("text", "")
        assert _wait_until(lambda: len(management.rows) == 2)
        assert warnings == []
    finally:
        management.filterText = ""
        qml_engine.warnings.disconnect(conn)


def test_inspector_and_settings_entries_route_to_savedata_page(
    qapp, qml_engine, qml_create, shell_fakes, tmp_path
):
    _seed_games(tmp_path)
    management = shell_fakes["savedata_management"]
    editor = shell_fakes["game_editor"]

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    main_win.requestActivate()
    assert QTest.qWaitForWindowActive(main_win)
    assert main_win.property("_subRoute") == ""

    # 游戏检查器入口切换到窗口内存档页
    editor.load("Alpha")
    editor.openSavedataManagement()
    assert _wait_until(lambda: main_win.property("_subRoute") == "savedata")
    assert main_win.findChild(QObject, "savedataPage") is not None

    # 返回主页面后，设置页入口同样路由到窗口内存档页（不新建顶层窗口）
    back_btn = main_win.findChild(QObject, "subRouteBackButton")
    QMetaObject.invokeMethod(back_btn, "click")
    assert _wait_until(lambda: main_win.property("_subRoute") == "")
    management.requestWindow()
    assert _wait_until(lambda: main_win.property("_subRoute") == "savedata")
    assert _savedata_windows() == []
    editor.close()


def test_library_conflict_dialog_formats_body_and_forwards_answer(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    library = shell_fakes["library_vm"]
    answers = []
    monkeypatch.setattr(library._session, "answer_conflict", lambda rid, res: answers.append((rid, res)))

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        conflicts = [
            {"rel_path": f"slot{i}.dat", "local_mtime": time.time() - 30, "remote_mtime": time.time() - 7200}
            for i in range(10)
        ]
        library.conflictPrompt.emit("req-42", "Summer Pockets", conflicts)
        dialog = main_win.findChild(QObject, "savedataConflictDialog")
        assert _wait_until(lambda: dialog is not None and dialog.property("opened") is True)

        body = dialog.property("body")
        assert "'Summer Pockets'" in body
        assert "slot7.dat" in body and "slot8.dat" not in body
        assert "...and 2 more" in body
        assert "just now" in body and "2.0 hr ago" in body

        buttons = [
            c for c in dialog.findChildren(QObject)
            if c.property("text") == "Keep Cloud Save" and c.metaObject().indexOfMethod("click()") >= 0
        ]
        assert len(buttons) == 1
        QMetaObject.invokeMethod(buttons[0], "click")
        assert _wait_until(lambda: answers == [("req-42", "prefer_remote")])
        assert _wait_until(lambda: dialog.property("opened") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)

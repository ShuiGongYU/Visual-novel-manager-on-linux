import time

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from viewmodels.game_editor_vm import GameEditorViewModel


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_inspector_edit_autosave_to_json_no_warnings(
    qapp, qml_engine, qml_create, shell_fakes
):
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    shell_fakes["library_vm"].refresh()
    editor: GameEditorViewModel = shell_fakes["game_editor"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 960
    height: 680
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        editor.load("CLANNAD")
        drawer = win.findChild(QObject, "inspectorDrawer")
        path_field = win.findChild(QObject, "inspectorPathField")
        assert drawer is not None and path_field is not None
        assert _wait_until(lambda: drawer.property("opened") is True)

        path_field.setProperty("text", "/games/clannad_edited.exe")
        QMetaObject.invokeMethod(path_field, "textEdited")
        QMetaObject.invokeMethod(path_field, "editingFinished")

        assert _wait_until(
            lambda: GameManager.get_game("CLANNAD").path == "/games/clannad_edited.exe",
            timeout_ms=2000,
        )
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_autocomplete_field_keyboard_navigation_and_escape(qapp, qml_engine, qml_create):
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            """
import QtQuick
import QtQuick.Controls.Basic
import components 1.0

ApplicationWindow {
    id: testWin
    width: 480
    height: 420
    visible: true
    property int chosenIndex: -1

    LAutocompleteField {
        id: field
        objectName: "autoField"
        x: 24
        y: 24
        width: 320
        onAccepted: function(idx) { testWin.chosenIndex = idx }
    }
}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        field = win.findChild(QObject, "autoField")
        input_item = field.property("inputField")
        popup = field.findChild(QObject, "autocompletePopup")
        assert field is not None and input_item is not None and popup is not None

        QMetaObject.invokeMethod(input_item, "forceActiveFocus")
        assert _wait_until(lambda: input_item.property("activeFocus") is True)

        field.setProperty(
            "model",
            [
                {"title": "CLANNAD", "id": "v4", "thumbUrl": "", "data": {}},
                {"title": "CLANNAD Side Stories", "id": "v5", "thumbUrl": "", "data": {}},
            ],
        )
        assert _wait_until(lambda: popup.property("opened") is True)

        # ↑↓ 循环后 Esc 关闭
        QTest.keyClick(win, Qt.Key.Key_Down)
        assert field.property("highlightedIndex") == 0
        QTest.keyClick(win, Qt.Key.Key_Down)
        assert field.property("highlightedIndex") == 1
        QTest.keyClick(win, Qt.Key.Key_Down)
        assert field.property("highlightedIndex") == 0
        QTest.keyClick(win, Qt.Key.Key_Up)
        assert field.property("highlightedIndex") == 1
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert _wait_until(lambda: popup.property("opened") is False)

        # 重新打开并通过 Enter 选中
        QMetaObject.invokeMethod(field, "openPopup")
        assert _wait_until(lambda: popup.property("opened") is True)
        QTest.keyClick(win, Qt.Key.Key_Down)
        QTest.keyClick(win, Qt.Key.Key_Return)
        assert _wait_until(lambda: win.property("chosenIndex") == 0)
        assert popup.property("opened") is False
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_savedata_config_sheet_smoke_and_exclusions(
    qapp, tmp_path, qml_engine, qml_create, shell_fakes
):
    GameManager.add_game("/games/savegame.exe", "SaveGame", config.NATIVE_PREFIX_NAME, "")
    editor: GameEditorViewModel = shell_fakes["game_editor"]
    editor.load("SaveGame")

    save_dir = tmp_path / "saves"
    inside_file = save_dir / "slot01.dat"
    outside_file = tmp_path / "outside.dat"
    save_dir.mkdir()
    inside_file.write_bytes(b"1")
    outside_file.write_bytes(b"2")

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 800
    height: 600
    visible: true
    Item {{
        id: rootItem
        anchors.fill: parent
        Loader {{
            id: sheetLoader
            objectName: "sheetLoader"
            anchors.fill: parent
            source: "{(QML_DIR / "dialogs" / "SavedataConfigSheet.qml").as_uri()}"
        }}
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        sheet = win.findChild(QObject, "sheetLoader").property("item")
        assert sheet is not None
        sheet.setProperty("backend", editor)
        sheet.accepted.connect(lambda cfg: editor.applySavedataConfig(cfg.toVariant()))
        sheet.openWithConfig(editor.savedataConfig(), str(tmp_path))
        assert _wait_until(lambda: sheet.property("opened") is True)

        sheet.addFolderPath(str(save_dir))
        raw_folders = sheet.property("folders")
        folders = raw_folders.toVariant() if hasattr(raw_folders, "toVariant") else raw_folders
        assert len(folders) == 1

        # 文件夹外的排除文件触发 Invalid File 提示
        sheet.addExclusionUrls([outside_file.as_uri()])
        invalid_dlg = sheet.findChild(QObject, "savedataInvalidFileDialog")
        assert invalid_dlg is not None
        assert _wait_until(lambda: invalid_dlg.property("opened") is True)
        QMetaObject.invokeMethod(invalid_dlg, "accept")
        assert _wait_until(lambda: invalid_dlg.property("opened") is False)

        # 文件夹内排除文件应记录相对路径并保存写回 GameManager
        sheet.addExclusionUrls([inside_file.as_uri()])
        save_btn = sheet.findChild(QObject, "saveSavedataConfigButton")
        QMetaObject.invokeMethod(save_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)

        saved = GameManager.get_game("SaveGame")
        assert saved.savedata.folders[0].path == str(save_dir)
        assert saved.savedata.folders[0].excluded == ["slot01.dat"]
        assert editor.savedataSummary == "1 folders (1 excluded)"
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_inspector_status_tags_and_developers_no_warnings(
    qapp, qml_engine, qml_create, shell_fakes
):
    from core.settings_manager import SettingsManager

    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Drama", "Pure", "Mystery"])
    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game(
        "CLANNAD",
        {"status": "not_started", "tags": ["Drama"], "developers": ["Key", "Visual Arts"]},
    )
    GameManager.add_game("/games/b.exe", "NoDevVN", config.NATIVE_PREFIX_NAME, "")
    lib = shell_fakes["library_vm"]
    lib.refresh()
    editor: GameEditorViewModel = shell_fakes["game_editor"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 960
    height: 760
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        editor.load("CLANNAD")
        drawer = win.findChild(QObject, "inspectorDrawer")
        status_seg = win.findChild(QObject, "inspectorStatusSegmented")
        devs_text = win.findChild(QObject, "inspectorDevelopersText")
        tag_field = win.findChild(QObject, "inspectorTagAddField")
        assert all(x is not None for x in (drawer, status_seg, devs_text, tag_field))
        assert _wait_until(lambda: drawer.property("opened") is True)

        # 游玩状态与开发商展示
        assert status_seg.property("currentIndex") == 0
        assert devs_text.property("text") == "Key, Visual Arts"

        status_seg.activated.emit(2)
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").status == "completed")
        assert _wait_until(lambda: status_seg.property("currentIndex") == 2)

        # 点胶囊 x 移除标签
        tags_flow = win.findChild(QObject, "inspectorTagsFlow")
        assert tags_flow is not None
        assert _wait_until(
            lambda: any(
                c.objectName() == "inspectorTagBadge" and c.property("text") == "Drama"
                for c in tags_flow.childItems()
            )
        )
        badges = [
            c
            for c in tags_flow.childItems()
            if c.objectName() == "inspectorTagBadge" and c.property("text") == "Drama"
        ]
        assert len(badges) == 1
        badges[0].removed.emit()
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").tags == [])

        # 自动补全过滤 + 选中添加 + 回车新建标签
        tag_field.setProperty("text", "Pu")
        qapp.processEvents()
        cand_model = tag_field.property("model")
        cand_list = cand_model.toVariant() if hasattr(cand_model, "toVariant") else cand_model
        assert cand_list == ["Pure"]
        tag_field.accepted.emit(0)
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").tags == ["Pure"])

        tag_field.setProperty("text", "Nakige")
        tag_field.returnPressed.emit()
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").tags == ["Pure", "Nakige"])
        assert "Nakige" in lib.allTags

        # 空开发商游戏展示 "—" 且无 VNDB ID 时刷新按钮禁用
        refresh_devs_btn = win.findChild(QObject, "inspectorRefreshDevelopersButton")
        assert refresh_devs_btn is not None
        assert refresh_devs_btn.property("enabled") is True

        editor.load("NoDevVN")
        assert _wait_until(lambda: devs_text.property("text") == "—")
        assert _wait_until(lambda: refresh_devs_btn.property("enabled") is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_inspector_refresh_developers_button_fills_current_game_only(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    from core.vndb_manager import VndbManager

    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.add_game("/games/b.exe", "OtherVN", config.NATIVE_PREFIX_NAME, "v5")
    lib = shell_fakes["library_vm"]
    lib.refresh()
    editor: GameEditorViewModel = shell_fakes["game_editor"]

    called_ids = []

    def _fake_batch(ids):
        called_ids.append(list(ids))
        return {"v4": ["Key"]}

    monkeypatch.setattr(VndbManager, "fetch_developers_batch", staticmethod(_fake_batch))

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 960
    height: 760
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        editor.load("CLANNAD")
        drawer = win.findChild(QObject, "inspectorDrawer")
        devs_text = win.findChild(QObject, "inspectorDevelopersText")
        refresh_btn = win.findChild(QObject, "inspectorRefreshDevelopersButton")
        assert all(x is not None for x in (drawer, devs_text, refresh_btn))
        assert _wait_until(lambda: drawer.property("opened") is True)
        assert _wait_until(lambda: refresh_btn.property("enabled") is True)

        QMetaObject.invokeMethod(refresh_btn, "click")
        assert _wait_until(lambda: GameManager.get_game("CLANNAD").developers == ["Key"])
        assert _wait_until(lambda: devs_text.property("text") == "Key")
        assert called_ids == [["v4"]]
        assert GameManager.get_game("OtherVN").developers == []
        assert _wait_until(lambda: lib.fillingDevelopers is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_inspector_many_tags_collapse_and_expand(qapp, qml_engine, qml_create, shell_fakes):
    many_tags = [f"Tag number {i}" for i in range(40)]
    GameManager.add_game("/games/a.exe", "TagHeavy", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("TagHeavy", {"tags": many_tags})
    shell_fakes["library_vm"].refresh()
    editor: GameEditorViewModel = shell_fakes["game_editor"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(
            f"""
import QtQuick
import QtQuick.Controls.Basic

ApplicationWindow {{
    width: 960
    height: 760
    visible: true
    Loader {{
        objectName: "pageLoader"
        anchors.fill: parent
        source: "{(QML_DIR / "pages" / "LibraryPage.qml").as_uri()}"
    }}
}}
"""
        )
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        editor.load("TagHeavy")
        clip = win.findChild(QObject, "inspectorTagsClip")
        toggle = win.findChild(QObject, "inspectorTagsToggleButton")
        flow = win.findChild(QObject, "inspectorTagsFlow")
        assert clip is not None and toggle is not None and flow is not None
        assert _wait_until(lambda: toggle.property("visible") is True)
        collapsed_height = clip.property("height")
        assert collapsed_height < flow.property("implicitHeight")

        QMetaObject.invokeMethod(toggle, "click")
        assert _wait_until(lambda: clip.property("height") >= flow.property("implicitHeight") - 1)

        QMetaObject.invokeMethod(toggle, "click")
        assert _wait_until(lambda: clip.property("height") <= collapsed_height + 1)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)

from __future__ import annotations

import time

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.game_manager import GameManager
from services.accounts.comment_publish_service import (
    OUTCOME_NEEDS_OVERWRITE,
    OUTCOME_NEEDS_STATUS,
    CommentPublishRequest,
)


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _find_quick_item(root: QObject, object_name: str) -> QObject | None:
    if root.objectName() == object_name:
        return root
    children = root.childItems() if hasattr(root, "childItems") else []
    for child in children:
        found = _find_quick_item(child, object_name)
        if found is not None:
            return found
    for child in root.children():
        found = _find_quick_item(child, object_name)
        if found is not None:
            return found
    return None


def test_comment_publish_labels_and_dialogs(qapp, qml_engine, qml_create, shell_fakes, monkeypatch):
    GameManager.add_game("/games/a.exe", "GameA", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("GameA", {"bangumi": "297264", "status": "not_started"})
    GameManager.add_game("/games/b.exe", "GameB", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("GameB", {"bangumi": "297265", "status": "playing"})
    shell_fakes["library_vm"].refresh()

    editor = shell_fakes["game_editor"]
    detail_vm = shell_fakes["game_detail"]
    publish_vm = shell_fakes["comment_publish"]

    calls = []
    monkeypatch.setattr(publish_vm, "publishComment", lambda g, t, p="": calls.append(("publish", g, t, p)))
    monkeypatch.setattr(publish_vm, "clearComment", lambda g, p: calls.append(("clear", g, p)))

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    editor.load("GameA")
    page = win.findChild(QObject, "gameDetailPage")
    assert page is not None
    assert _wait_until(lambda: page.property("opened") is True)

    public_check = win.findChild(QObject, "detailNotePublicCheck")
    note_input = win.findChild(QObject, "detailNoteInputArea")
    add_btn = win.findChild(QObject, "detailAddNoteButton")
    assert public_check.property("text") == "Upload to Bangumi"

    # B: 勾选上传到 Bangumi 后添加短评
    note_input.setProperty("text", "First review")
    public_check.setProperty("checked", True)
    QMetaObject.invokeMethod(add_btn, "click")
    assert _wait_until(lambda: len(detail_vm.notes) == 1)
    note_id = detail_vm.notes[0]["id"]
    assert ("publish", "GameA", "First review", "") in calls

    assert _wait_until(lambda: _find_quick_item(page, f"detailNoteToggleUploadButton_{note_id}") is not None)
    toggle_btn = _find_quick_item(page, f"detailNoteToggleUploadButton_{note_id}")
    assert toggle_btn is not None
    assert toggle_btn.property("text") == "Keep Local Only"

    # F: 对已上传短评点「仅保留本地」弹出三按钮对话框
    QMetaObject.invokeMethod(toggle_btn, "click")
    confirm_dlg = win.findChild(QObject, "detailConfirmDialog")
    assert confirm_dlg is not None
    assert _wait_until(lambda: confirm_dlg.property("opened") is True)
    assert confirm_dlg.property("confirmText") == "Also Clear Online"
    assert confirm_dlg.property("alternateText") == "Local Only"

    alt_btn = confirm_dlg.findChild(QObject, "confirmAlternateButton")
    QMetaObject.invokeMethod(alt_btn, "click")
    assert _wait_until(lambda: not detail_vm.notes[0]["isPublic"])
    assert len(calls) == 1

    # B: 对本地短评点「Upload to Bangumi」
    assert _wait_until(lambda: toggle_btn.property("text") == "Upload to Bangumi")
    QMetaObject.invokeMethod(toggle_btn, "click")
    assert _wait_until(lambda: detail_vm.notes[0]["isPublic"])
    assert calls[-1] == ("publish", "GameA", "First review", "")

    # F: 对已上传短评点删除 -> 同时清空线上
    del_btn = _find_quick_item(page, f"detailNoteDeleteButton_{note_id}")
    assert del_btn is not None
    QMetaObject.invokeMethod(del_btn, "click")
    assert _wait_until(lambda: confirm_dlg.property("opened") is True)
    accept_btn = confirm_dlg.findChild(QObject, "confirmAcceptButton")
    QMetaObject.invokeMethod(accept_btn, "click")
    assert _wait_until(lambda: len(detail_vm.notes) == 0)
    assert calls[-1] == ("clear", "GameA", "First review")

    # C: 弹窗显示状态选择
    req_a = CommentPublishRequest(
        request_id=10,
        game_name="GameA",
        bangumi_id="297264",
        action="publish",
        comment="Hello",
        local_status="not_started",
    )
    publish_vm._pending_prompt = req_a
    publish_vm._prompt_state = OUTCOME_NEEDS_STATUS
    publish_vm.changed.emit()

    dlg = win.findChild(QObject, "commentPublishDialog")
    assert dlg is not None
    assert _wait_until(lambda: dlg.property("opened") is True)
    assert dlg.property("title") == "Add to Bangumi Collection"

    # 切换游戏自动取消待决弹窗并关闭对话框
    editor.load("GameB")
    assert _wait_until(lambda: not publish_vm.promptVisible)
    assert _wait_until(lambda: not dlg.property("opened"))

    # D: 覆盖确认弹窗展示线上与新内容
    req_b = CommentPublishRequest(
        request_id=11,
        game_name="GameB",
        bangumi_id="297265",
        action="publish",
        comment="New B",
        local_status="playing",
    )
    publish_vm._pending_prompt = req_b
    publish_vm._prompt_state = OUTCOME_NEEDS_OVERWRITE
    publish_vm._prompt_remote_comment = "Remote B"
    publish_vm.changed.emit()
    assert _wait_until(lambda: dlg.property("opened") is True)
    assert dlg.property("title") == "Overwrite Bangumi Comment?"
    assert win.findChild(QObject, "commentPublishRemoteText").property("text") == "Remote B"
    assert win.findChild(QObject, "commentPublishNewText").property("text") == "New B"
    publish_vm.cancelPrompt()


def test_status_choice_resets_and_escape_cancels(qapp, qml_engine, qml_create, shell_fakes, monkeypatch):
    GameManager.add_game("/games/a.exe", "GameA", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("GameA", {"bangumi": "297264", "status": "not_started"})
    shell_fakes["library_vm"].refresh()
    publish_vm = shell_fakes["comment_publish"]
    sent = []
    monkeypatch.setattr(publish_vm, "_enqueue", sent.append)

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    shell_fakes["game_editor"].load("GameA")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)
    dlg = win.findChild(QObject, "commentPublishDialog")
    segmented = win.findChild(QObject, "commentPublishStatusSegmented")
    confirm = win.findChild(QObject, "commentPublishConfirmButton")

    def _prompt():
        publish_vm._pending_prompt = CommentPublishRequest(
            request_id=20, game_name="GameA", bangumi_id="297264", action="publish", comment="Hello"
        )
        publish_vm._prompt_state = OUTCOME_NEEDS_STATUS
        publish_vm.changed.emit()
        assert _wait_until(lambda: dlg.property("opened") is True)

    _prompt()
    segmented.setProperty("currentIndex", 1)
    QMetaObject.invokeMethod(confirm, "click")
    assert sent[-1].chosen_status == "completed"
    assert _wait_until(lambda: dlg.property("visible") is False)

    # 再次打开时显示项与实际提交项一致
    _prompt()
    assert segmented.property("currentIndex") == 0
    QMetaObject.invokeMethod(confirm, "click")
    assert sent[-1].chosen_status == "playing"
    assert _wait_until(lambda: dlg.property("visible") is False)

    _prompt()
    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert _wait_until(lambda: not publish_vm.promptVisible)
    assert _wait_until(lambda: dlg.property("visible") is False)
    assert page.property("opened") is True
    assert len(sent) == 2


def test_checkbox_resets_after_mouse_click_add_note(qapp, qml_engine, qml_create, shell_fakes, monkeypatch):
    GameManager.add_game("/games/a.exe", "GameA", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("GameA", {"bangumi": "297264", "status": "playing"})
    shell_fakes["library_vm"].refresh()
    publish_vm = shell_fakes["comment_publish"]
    monkeypatch.setattr(publish_vm, "publishComment", lambda *_: None)

    win = qml_create(QML_DIR / "Main.qml")
    win.resize(1200, 1200)
    assert QTest.qWaitForWindowExposed(win)
    shell_fakes["game_editor"].load("GameA")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)
    QTest.qWait(300)

    chk = win.findChild(QObject, "detailNotePublicCheck")
    inp = win.findChild(QObject, "detailNoteInputArea")
    add_btn = win.findChild(QObject, "detailAddNoteButton")
    fill_spring = chk.findChild(QObject, "fillSpring")
    stroke_spring = chk.findChild(QObject, "checkStrokeSpring")

    chk_pos = chk.mapToScene(chk.boundingRect().center()).toPoint()
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, pos=chk_pos)
    assert _wait_until(lambda: chk.property("checked") is True)

    inp.setProperty("text", "Mouse regression note")
    add_pos = add_btn.mapToScene(add_btn.boundingRect().center()).toPoint()
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, pos=add_pos)
    assert _wait_until(lambda: len(shell_fakes["game_detail"].notes) == 1)
    assert inp.property("text") == ""
    assert chk.property("checked") is False
    assert _wait_until(lambda: fill_spring.property("value") < 0.05)
    assert _wait_until(lambda: stroke_spring.property("value") < 0.05)


def test_metadata_auto_sync_switch_and_main_toast(qapp, qml_engine, qml_create, shell_fakes):
    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    shell_fakes["nav"].activate("settings")
    shell_fakes["settings_nav"].activate("settings.metadata")

    assert _wait_until(lambda: win.findChild(QObject, "bangumiAutoSyncStateSwitch") is not None)
    sw = win.findChild(QObject, "bangumiAutoSyncStateSwitch")
    # 未登录 Bangumi 时开关置灰
    assert sw.property("enabled") is False

    # 详情页未打开时发出 toastRequested，主窗口仍能显示提示且不重复
    assert win.findChild(QObject, "gameDetailPage") is None
    toast = win.findChild(QObject, "globalToast")
    assert toast is not None
    before = int(toast.property("count"))
    shell_fakes["comment_publish"].toastRequested.emit("Synced to Bangumi.", "success")
    assert _wait_until(lambda: int(toast.property("count")) == before + 1)

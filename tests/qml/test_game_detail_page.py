from __future__ import annotations

import time

from PySide6.QtCore import Q_ARG, QCoreApplication, QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.accounts.collection_sync import SyncFieldDiff, SyncPreview
from core.game_manager import GameManager
from core.metadata.detail import (
    CharacterInfo,
    DetailImage,
    DetailTag,
    GameDetail,
    StaffInfo,
)
from core.metadata.detail_store import DetailStore


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def test_game_detail_page_tabs_empty_state_and_no_warnings(
    qapp, qml_engine, qml_create, shell_fakes, ensure_popup
):
    store = DetailStore()
    detail = GameDetail(
        descriptions={"vndb": "A story [b]about[/b] memories. [spoiler]hidden[/spoiler]"},
        ratings={"vndb": 8.4},
        release_date="2020-06-18",
        length_minutes=780,
        engine="KiriKiri",
        tags=[
            DetailTag(name="Sci-Fi", spoiler=0, sensitive=False),
            DetailTag(name="Twist", spoiler=2, sensitive=False),
        ],
        characters=[
            CharacterInfo(
                source="vndb",
                id="c1",
                name="Atri",
                role="main",
                voice_actors=["Akao Hikaru"],
                description="High-performance robot.",
                birthday="07-12",
                height=149,
            )
        ],
        staff=[
            StaffInfo(source="vndb", id="s1", name="Konno", role="scenario"),
        ],
        screenshots=[
            DetailImage(url="https://img/s1.jpg", sensitive=False),
        ],
    )
    did = store.save("", detail)

    GameManager.add_game("/games/a.exe", "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"detail_id": did, "developers": ["Frontwing"]})
    GameManager.add_game("/games/empty.exe", "EmptyGame", config.NATIVE_PREFIX_NAME, "")
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]
    detail_vm = shell_fakes["game_detail"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(win)
        editor.load("ATRI")
        page = win.findChild(QObject, "gameDetailPage")
        assert page is not None
        assert _wait_until(lambda: page.property("opened") is True)
        assert _wait_until(lambda: detail_vm.hasDetail is True)

        # 概览剧透标签默认隐藏
        spoiler_btn = win.findChild(QObject, "detailSpoilerTagsToggle")
        assert spoiler_btn is not None
        assert spoiler_btn.property("visible") is True
        QMetaObject.invokeMethod(spoiler_btn, "click")
        assert _wait_until(lambda: detail_vm.showSpoilerTags is True)

        # 切换全部分页
        for idx in (1, 2, 3, 4, 0):
            QMetaObject.invokeMethod(page, "setTab", Q_ARG("QVariant", idx))
            assert _wait_until(lambda i=idx: page.property("currentTab") == i)

        # 空状态游戏
        editor.load("EmptyGame")
        empty_card = win.findChild(QObject, "detailEmptyStateCard")
        assert empty_card is not None
        assert _wait_until(lambda: empty_card.property("visible") is True)

        # 同步对话框状态渲染
        sync_vm = shell_fakes["collection_sync"]
        preview = SyncPreview(
            platform="bangumi",
            direction="download",
            game_name="ATRI",
            remote_id="297264",
            remote_exists=True,
            diffs=(
                SyncFieldDiff("status", "not_started", "on_hold", True, True, True, "mapped_dropped_to_on_hold"),
                SyncFieldDiff("rating", 0, 8, True, True, True, ""),
            ),
            remote_snapshot=(),
            local_snapshot=(),
        )
        sync_vm._apply_preview(preview)
        sync_dlg = ensure_popup(empty_card, "syncDialog")
        assert sync_dlg is not None
        QMetaObject.invokeMethod(sync_dlg, "open")
        assert _wait_until(lambda: sync_dlg.property("opened") is True)
        QMetaObject.invokeMethod(sync_dlg, "close")
        sync_vm.cancel()

        # 窄窗口不产生 QML 警告
        win.setWidth(640)
        qapp.processEvents()

        # 匹配面板两页切换且无警告
        QMetaObject.invokeMethod(page, "openMatchSheet")
        match_sheet = win.findChild(QObject, "gameMatchSheet")
        assert match_sheet is not None
        assert _wait_until(lambda: match_sheet.property("opened") is True)
        detail_vm.setMatchTab(0)
        qapp.processEvents()
        detail_vm.setMatchTab(1)
        qapp.processEvents()
        QMetaObject.invokeMethod(match_sheet, "close")
        assert _wait_until(lambda: match_sheet.property("opened") is False)

        # 新建游戏进入 Settings；打开其他游戏回到 Overview
        editor.startCreate()
        assert _wait_until(lambda: page.property("currentTab") == 4)
        editor.load("ATRI")
        assert _wait_until(lambda: page.property("currentTab") == 0)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_match_sheet_keeps_focus_while_typing(qapp, qml_engine, qml_create, shell_fakes):
    store = DetailStore()
    did = store.save("", GameDetail(descriptions={"vndb": "Old"}, engine="KiriKiri"))
    GameManager.add_game("/games/typing.exe", "Typing", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("Typing", {"detail_id": did})
    detail_vm = shell_fakes["game_detail"]
    detail_vm.load("Typing")
    win = qml_create(
        f"""
import QtQuick
import QtQuick.Controls.Basic
import "{(QML_DIR / "pages" / "library").as_uri()}"

ApplicationWindow {{
    width: 1080
    height: 760
    visible: true
    GameMatchSheet {{ objectName: "sheetUnderTest" }}
}}
"""
    )
    assert QTest.qWaitForWindowExposed(win)
    sheet = win.findChild(QObject, "sheetUnderTest")
    QMetaObject.invokeMethod(sheet, "openSheet")
    assert _wait_until(lambda: sheet.property("opened") is True)
    detail_vm.setMatchTab(1)
    qapp.processEvents()

    def _field(item=None):
        # Repeater 的委托不在 QObject 子树中，按可视树查找
        for child in (item or win.contentItem()).childItems():
            if child.objectName() == "fieldInput_engine" and child.isVisible():
                return child
            found = _field(child)
            if found is not None:
                return found
        return None

    field = _field()
    field.forceActiveFocus()
    field.setProperty("cursorPosition", 4)
    for ch in "ABC":
        QTest.keyClick(win, ch)
        qapp.processEvents()
    assert _field() is field
    assert field.property("activeFocus") is True
    assert field.property("text") == "KiriABCKiri"
    assert field.property("cursorPosition") == 7
    assert next(f for f in detail_vm.matchFields if f["key"] == "engine")["locked"] is True


def test_game_detail_notes_draft_focus_and_public_uniqueness(
    qapp, qml_engine, qml_create, shell_fakes
):
    GameManager.add_game("/games/n1.exe", "NoteGameA", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/n2.exe", "NoteGameB", config.NATIVE_PREFIX_NAME, "")
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]
    detail_vm = shell_fakes["game_detail"]

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    editor.load("NoteGameA")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)

    note_input = win.findChild(QObject, "detailNoteInputArea")
    public_check = win.findChild(QObject, "detailNotePublicCheck")
    add_btn = win.findChild(QObject, "detailAddNoteButton")
    private_switch = win.findChild(QObject, "detailPrivateCommentSwitch")
    assert note_input is not None and add_btn is not None and private_switch is not None

    # 初始无公开短评时私密开关隐藏
    assert private_switch.property("visible") is False

    # 输入后保持焦点，切游戏保留草稿且不自动落盘
    note_input.forceActiveFocus()
    note_input.setProperty("text", "Draft for A")
    public_check.setProperty("checked", True)
    qapp.processEvents()
    assert note_input.property("activeFocus") is True
    assert detail_vm.notes == []

    editor.load("NoteGameB")
    assert _wait_until(lambda: note_input.property("text") == "")
    assert detail_vm.notes == []

    editor.load("NoteGameA")
    assert _wait_until(lambda: note_input.property("text") == "Draft for A")
    assert public_check.property("checked") is True

    # 添加公开短评后私密开关显示；再添加第二条公开短评时仍保持唯一公开
    QMetaObject.invokeMethod(add_btn, "click")
    assert _wait_until(lambda: len(detail_vm.notes) == 1)
    assert private_switch.property("visible") is True

    note_input.setProperty("text", "Second public")
    public_check.setProperty("checked", True)
    QMetaObject.invokeMethod(add_btn, "click")
    assert _wait_until(lambda: len(detail_vm.notes) == 2)
    assert sum(1 for n in detail_vm.notes if n["isPublic"]) == 1
    assert detail_vm.comment == "Second public"


def test_game_detail_reviews_states_and_incremental_update(
    qapp, qml_engine, qml_create, shell_fakes
):
    GameManager.add_game("/games/r1.exe", "RevGame", config.NATIVE_PREFIX_NAME, "")
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]
    reviews_vm = shell_fakes["game_reviews"]

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    editor.load("RevGame")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)

    state_map = {
        "loading": "reviewsLoadingState",
        "empty": "reviewsEmptyState",
        "error": "reviewsErrorState",
        "unmatched": "reviewsUnmatchedState",
        "login_required": "reviewsLoginState",
        "ready": "reviewsListContainer",
    }

    for status, obj_name in state_map.items():
        reviews_vm._status = status
        if status == "ready":
            reviews_vm._raw_items = [
                {"id": "1", "nickname": "Alice", "avatarUrl": "", "rate": 9, "text": "Great!", "updatedAtEpoch": 1700000000}
            ]
            reviews_vm._total = 1
        reviews_vm.stateChanged.emit()
        qapp.processEvents()
        for other_status, other_name in state_map.items():
            item = win.findChild(QObject, other_name)
            assert item is not None, other_name
            assert item.property("visible") is (other_status == status), (status, other_name)

    # 模拟头像异步就绪时仅增量更新字段
    reviews_vm._raw_items[0]["nickname"] = "AliceUpdated"
    reviews_vm.stateChanged.emit()
    qapp.processEvents()
    list_box = win.findChild(QObject, "reviewsListContainer")
    assert list_box.property("visible") is True


def test_game_detail_screenshots_button_and_viewer_dual_source(
    qapp, qml_engine, qml_create, shell_fakes, tmp_path, ensure_popup
):
    store = DetailStore()
    shot_file = tmp_path / "shot.png"
    shot_file.write_bytes(b"fake")
    did = store.save("", GameDetail(screenshots=[DetailImage(url="https://img/s1.jpg", local_path=str(shot_file))]))
    GameManager.add_game("/games/s1.exe", "ShotGame", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("ShotGame", {"detail_id": did})
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]
    shots_vm = shell_fakes["game_screenshots"]

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    editor.load("ShotGame")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)
    QMetaObject.invokeMethod(page, "setTab", Q_ARG("QVariant", 3))
    assert _wait_until(lambda: page.property("currentTab") == 3)

    capture_btn = win.findChild(QObject, "captureScreenshotButton")
    assert capture_btn is not None
    assert capture_btn.property("enabled") is False

    shots_vm._can_capture = True
    shots_vm.canCaptureChanged.emit()
    qapp.processEvents()
    assert capture_btn.property("enabled") is True

    shots_vm._capturing = True
    shots_vm.capturingChanged.emit()
    qapp.processEvents()
    assert capture_btn.property("enabled") is False
    assert capture_btn.property("text") == "Capturing..."

    # 查看器支持资料图与本地截图两种数据源
    viewer = ensure_popup(capture_btn, "screenshotViewer")
    assert viewer is not None
    QMetaObject.invokeMethod(viewer, "openAt", Q_ARG("QVariant", 0))
    assert _wait_until(lambda: viewer.property("opened") is True)
    assert viewer.property("localMode") is False
    QMetaObject.invokeMethod(viewer, "close")

    local_list = [{"url": shot_file.as_uri(), "name": "shot.png", "takenAt": "2026-01-01 12:00", "location": "app"}]
    QMetaObject.invokeMethod(
        viewer,
        "openWithShots",
        Q_ARG("QVariant", local_list),
        Q_ARG("QVariant", 0),
        Q_ARG("QVariant", True),
    )
    assert _wait_until(lambda: viewer.property("opened") is True)
    assert viewer.property("localMode") is True
    assert viewer.property("imgUrl") == shot_file.as_uri()
    QMetaObject.invokeMethod(viewer, "close")


def test_main_detail_back_button_location_and_close(qapp, qml_create, shell_fakes):
    GameManager.add_game("/games/back.exe", "BackGame", config.NATIVE_PREFIX_NAME, "")
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    editor.load("BackGame")
    detail = main_win.findChild(QObject, "gameDetailPage")
    back_btn = main_win.findChild(QObject, "detailBackButton")
    assert _wait_until(lambda: detail.property("opened") is True)
    assert back_btn is not None
    assert back_btn.property("visible") is True
    assert back_btn.property("sourceItem") is not None

    QMetaObject.invokeMethod(back_btn, "click")
    assert _wait_until(lambda: detail.property("opened") is False)


def _wheel(win, item, delta_y: int) -> None:
    pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    event = QWheelEvent(
        pos,
        QPointF(win.mapToGlobal(pos.toPoint())),
        QPoint(),
        QPoint(0, delta_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QCoreApplication.sendEvent(win, event)


def test_overview_gallery_wheel_and_synopsis_animation(qapp, qml_engine, qml_create, shell_fakes, ensure_popup):
    store = DetailStore()
    did = store.save(
        "",
        GameDetail(
            descriptions={"vndb": "\n".join(f"Line {i}" for i in range(30))},
            tags=[
                DetailTag(name=f"Meta tag {i}", spoiler=0 if i % 4 == 0 else 2, sensitive=False)
                for i in range(40)
            ],
            screenshots=[DetailImage(url=f"https://img/s{i}.jpg", sensitive=False) for i in range(9)],
        ),
    )
    GameManager.add_game("/games/a.exe", "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"detail_id": did})
    shell_fakes["library_vm"].refresh()

    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        win = qml_create(QML_DIR / "Main.qml")
        win.setProperty("width", 1080)
        win.setProperty("height", 900)
        assert QTest.qWaitForWindowExposed(win)
        shell_fakes["game_editor"].load("ATRI")
        page = win.findChild(QObject, "gameDetailPage")
        assert _wait_until(lambda: page.property("opened") is True)
        toggle = win.findChild(QObject, "detailSynopsisToggle")
        gallery = win.findChild(QObject, "overviewGalleryList")
        assert _wait_until(lambda: toggle.property("visible") is True)
        QTest.qWait(600)

        # 资料图片位于概览第一排
        stats = win.findChild(QObject, "overviewStatGrid")
        assert gallery.mapToScene(QPointF(0, 0)).y() < stats.mapToScene(QPointF(0, 0)).y()

        for name in ("detailSynopsisToggle", "detailSpoilerTagsToggle"):
            button = win.findChild(QObject, name)
            assert button.property("leftPadding") == button.property("rightPadding")

        # 展开与收起都经过中间高度
        for clip_name, toggle_name in (
            ("detailSynopsisClip", "detailSynopsisToggle"),
            ("detailMetaTagsClip", "detailSpoilerTagsToggle"),
        ):
            clip = win.findChild(QObject, clip_name)
            toggle = win.findChild(QObject, toggle_name)
            closed = clip.height()
            assert closed > 0
            for expanded in (True, False):
                QMetaObject.invokeMethod(toggle, "click")
                heights = []
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    heights.append(clip.height())
                    QTest.qWait(10)
                full = clip.property("expandedHeight") if expanded else full
                assert any(closed + 5 < h < full - 5 for h in heights)
                assert abs(clip.height() - (full if expanded else closed)) < 1
            assert full > closed * 2

        # 滚轮横移，到头后交给页面
        outer = gallery.parentItem()
        while outer.property("contentY") is None:
            outer = outer.parentItem()
        end = gallery.property("contentWidth") - gallery.width()
        _wheel(win, gallery, -120)
        assert _wait_until(lambda: abs(gallery.property("contentX") - 256) < 1)
        assert outer.property("contentY") == 0
        for _ in range(12):
            if gallery.property("contentX") >= end - 1:
                break
            _wheel(win, gallery, -120)
            QTest.qWait(260)
        assert abs(gallery.property("contentX") - end) < 1
        assert outer.property("contentY") == 0
        _wheel(win, gallery, -120)
        assert _wait_until(lambda: outer.property("contentY") > 0)

        # 大图预览滚轮切换
        viewer = ensure_popup(outer, "screenshotViewer")
        QMetaObject.invokeMethod(viewer, "openAt", Q_ARG("QVariant", 0))
        assert _wait_until(lambda: viewer.property("opened") is True)
        content = viewer.property("contentItem")
        _wheel(win, content, -120)
        assert _wait_until(lambda: viewer.property("currentIndex") == 1)
        _wheel(win, content, 120)
        assert _wait_until(lambda: viewer.property("currentIndex") == 0)
        assert [w.toString() for w in warnings] == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_reopen_detail_keeps_tab_bar_and_content_in_sync(qapp, qml_create, shell_fakes, tmp_path):
    exe = tmp_path / "game.exe"
    exe.touch()
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "")
    shell_fakes["library_vm"].refresh()
    editor = shell_fakes["game_editor"]

    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    editor.load("ATRI")
    page = win.findChild(QObject, "gameDetailPage")
    assert _wait_until(lambda: page.property("opened") is True)
    tabs = win.findChild(QObject, "detailTabSegmented")

    QMetaObject.invokeMethod(tabs, "_select", Q_ARG("QVariant", 4))
    assert page.property("currentTab") == 4
    assert tabs.property("currentIndex") == 4

    QMetaObject.invokeMethod(page, "close")
    assert _wait_until(lambda: editor.mode == "")
    editor.load("ATRI")
    assert _wait_until(lambda: page.property("opened") is True)
    assert page.property("currentTab") == 0
    assert tabs.property("currentIndex") == 0

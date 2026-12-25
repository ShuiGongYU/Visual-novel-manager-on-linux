import time

from PySide6.QtCore import QMetaObject, QObject, Q_ARG
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtTest import QTest

from app import QML_DIR
from core.game_log import GameLogRecorder
from viewmodels.game_log_filter import MAX_DISPLAY_LINES
from viewmodels.game_logs_vm import GameLogs


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _find_flickable(area: QObject) -> QObject:
    stack = [area]
    while stack:
        node = stack.pop()
        if node is not area and node.property("contentY") is not None:
            return node
        stack.extend(node.childItems())
    raise AssertionError("未找到日志滚动视图")


def test_qml_log_page_append_preserves_selection_and_plain_text(
    qapp, qml_create, shell_fakes
):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    lib_vm = shell_fakes["library_vm"]
    lib_vm.set_search_text("keep-me")

    rec = GameLogRecorder("PlainGame", keep_sessions=5)
    try:
        rec.write_line("hello <b>literal</b> world")
        rec.write_line("0024:warn:sample warning")

        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "PlainGame"))

        area = main_win.findChild(QObject, "logTextArea")
        assert _wait_until(lambda: area is not None and "<b>literal</b>" in area.property("text"))
        fmt_expr = QQmlExpression(qmlContext(area), area, "textFormat === TextEdit.PlainText")
        val, is_undef = fmt_expr.evaluate()
        assert is_undef is False and val is True

        text = area.property("text")
        idx = text.index("literal")
        text_edit = next(
            c for c in area.findChildren(QObject) if c.property("textDocument") is not None
        )
        QMetaObject.invokeMethod(text_edit, "select", Q_ARG(int, idx), Q_ARG(int, idx + 7))
        assert text_edit.property("selectedText") == "literal"

        rec.write_line("appended live line")
        logs_vm._poll_active()
        assert _wait_until(lambda: "appended live line" in area.property("text"))
        assert text_edit.property("selectedText") == "literal"

        logs_vm.setSearchText("literal")
        assert logs_vm.searchText == "literal"
        QMetaObject.invokeMethod(main_win, "goBack")
        assert _wait_until(lambda: logs_vm.searchText == "")
        assert lib_vm.searchText == "keep-me"
    finally:
        rec.finish(0)


def test_qml_log_page_over_limit_stays_at_bottom_and_handles_burst(
    qapp, qml_create, shell_fakes
):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    rec = GameLogRecorder("OverLimitGame", keep_sessions=5)
    for i in range(MAX_DISPLAY_LINES + 50):
        rec.write_line(f"hist-{i:05d}")
    rec.finish(0)

    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "OverLimitGame"))

    area = main_win.findChild(QObject, "logTextArea")
    banner = main_win.findChild(QObject, "logTruncationBanner")
    assert _wait_until(lambda: logs_vm.loading is False and logs_vm.truncated is True)
    assert _wait_until(lambda: banner is not None and banner.property("visible") is True)

    flick = _find_flickable(area)
    bottom_inset = area.property("bottomContentInset")

    def _end() -> float:
        return flick.property("contentHeight") + bottom_inset - flick.height()

    # 出现截断提示条后仍应停在底部
    assert _wait_until(lambda: abs(flick.property("contentY") - _end()) <= 2)

    # 单批写入 12000 行后，文本区与 _lines 行数保持一致
    burst = [f"burst-{i:05d}" for i in range(12000)]
    logs_vm._append_raw_lines(burst)
    assert _wait_until(lambda: len(logs_vm._lines) == MAX_DISPLAY_LINES)
    assert len(area.property("text").split("\n")) == MAX_DISPLAY_LINES


def test_qml_log_page_trim_compensates_scroll_and_shifts_search(
    qapp, qml_create, shell_fakes
):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    rec = GameLogRecorder("TrimGame", keep_sessions=5)
    try:
        for i in range(MAX_DISPLAY_LINES):
            rec.write_line(f"row-{i:05d}" + (" NEEDLE" if i in (1, 100, 200) else ""))

        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "TrimGame"))

        area = main_win.findChild(QObject, "logTextArea")
        assert _wait_until(lambda: area is not None and "row-04999" in area.property("text"))

        # 选中第二个命中（row-00100），裁剪掉前 10 行（包含 row-00001）后仍应指向 row-00100
        logs_vm.setSearchText("NEEDLE")
        assert logs_vm.matchCount == 3
        logs_vm.nextMatch()
        assert logs_vm.matchStatusText == "2/3"

        flick = _find_flickable(area)
        top_inset = area.property("topContentInset")
        # 滚动到中部（不在底部）
        mid_y = max(-top_inset + 200, flick.property("contentHeight") * 0.4)
        flick.setProperty("contentY", mid_y)
        QTest.qWait(50)
        before_y = flick.property("contentY")

        for j in range(10):
            rec.write_line(f"extra-{j:03d}")
        logs_vm._poll_active()
        assert _wait_until(lambda: "extra-009" in area.property("text"))

        # 命中总数从 3 变 2，当前命中平移到 0（仍指 row-00100）
        assert logs_vm.matchCount == 2
        assert logs_vm.matchStatusText == "1/2"

        # 删掉前 10 行后内容整体上移，视图随之上移同样的高度
        line_height = flick.property("contentHeight") / MAX_DISPLAY_LINES
        shift = before_y - flick.property("contentY")
        assert abs(shift - 10 * line_height) <= line_height
    finally:
        rec.finish(0)


def test_qml_log_page_horizontal_jump_for_long_line(
    qapp, qml_create, shell_fakes
):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    rec = GameLogRecorder("LongLineGame", keep_sessions=5)
    try:
        rec.write_line(("x" * 260) + " FAR_RIGHT_MATCH")
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "LongLineGame"))

        area = main_win.findChild(QObject, "logTextArea")
        assert _wait_until(lambda: area is not None and "FAR_RIGHT_MATCH" in area.property("text"))
        flick = _find_flickable(area)
        assert flick.property("contentX") == 0

        # 跳到超长行右侧匹配时应横向滚动
        logs_vm.setSearchText("FAR_RIGHT_MATCH")
        assert _wait_until(lambda: flick.property("contentX") > 0)
    finally:
        rec.finish(0)


def test_qml_general_page_warning_level_and_logs_button(qapp, qml_create, shell_fakes):
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    shell_fakes["nav"].activate("settings")

    assert _wait_until(lambda: main_win.findChild(QObject, "logLevelCombo") is not None)
    combo = main_win.findChild(QObject, "logLevelCombo")
    assert combo.property("model") == ["DEBUG", "INFO", "WARNING", "ERROR"]

    open_btn = main_win.findChild(QObject, "openLogsFolderButton")
    assert open_btn is not None


def test_qml_log_page_keeps_position_a_few_lines_above_bottom(qapp, qml_create, shell_fakes):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    rec = GameLogRecorder("NearBottom", keep_sessions=5)
    try:
        for i in range(3000):
            rec.write_line(f"row-{i:05d}")
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "NearBottom"))
        area = main_win.findChild(QObject, "logTextArea")
        assert _wait_until(lambda: area is not None and "row-02999" in area.property("text"))
        flick = _find_flickable(area)

        def _end() -> float:
            return flick.property("contentHeight") + area.property("bottomContentInset") - flick.height()

        assert _wait_until(lambda: abs(flick.property("contentY") - _end()) <= 2)
        scrolled_up = flick.property("contentY") - 80
        flick.setProperty("contentY", scrolled_up)
        rec.write_line("late line")
        logs_vm._poll_active()
        assert _wait_until(lambda: "late line" in area.property("text"))
        QTest.qWait(50)
        assert abs(flick.property("contentY") - scrolled_up) <= 1
    finally:
        rec.finish(0)


def test_qml_log_page_empty_text_distinguishes_filter_from_missing(qapp, qml_create, shell_fakes):
    logs_vm: GameLogs = shell_fakes["game_logs"]
    rec = GameLogRecorder("CleanGame", keep_sessions=5)
    rec.write_line("all good")
    rec.finish(0)
    main_win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(main_win)
    QMetaObject.invokeMethod(main_win, "openLogPage", Q_ARG("QVariant", "CleanGame"))
    assert _wait_until(lambda: logs_vm.hasLogs)

    logs_vm.setLevelFilter("error")
    empty_text = main_win.findChild(QObject, "logEmptyText")
    assert _wait_until(lambda: not logs_vm.loading and not logs_vm.hasLogs)
    assert empty_text.property("text") == "No log lines match the current filter."

    logs_vm.openGame("NeverLaunched")
    assert empty_text.property("text") == "No logs available for this game."

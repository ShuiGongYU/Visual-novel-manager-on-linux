import time

from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.accounts import credentials
from core.settings_manager import SettingsManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _open_metadata_settings(qml_create, shell_fakes):
    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    shell_fakes["nav"].activate("settings")
    assert _wait_until(lambda: win.findChild(QObject, "settingsPage") is not None)
    shell_fakes["settings_nav"].activate("settings.metadata")
    assert _wait_until(lambda: win.findChild(QObject, "metadataSettingsPage") is not None)
    return win, win.findChild(QObject, "metadataSettingsPage")


def _click(control):
    QMetaObject.invokeMethod(control, "click")


def test_metadata_page_accounts_and_blur_switch(qapp, qml_engine, qml_create, shell_fakes, monkeypatch):
    accounts = shell_fakes["accounts"]
    settings = SettingsManager()
    monkeypatch.setattr(accounts._service, "bangumi_oauth_available", lambda: False)
    opened_urls = []
    accounts._url_opener = opened_urls.append

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win, page = _open_metadata_settings(qml_create, shell_fakes)

        # 模糊敏感图片开关
        blur_switch = page.findChild(QObject, "metadataBlurSensitiveSwitch")
        assert blur_switch is not None
        initial_blur = bool(blur_switch.property("checked"))
        _click(blur_switch)
        assert _wait_until(
            lambda: bool(settings.get(config.USER_CONF_METADATA, {}).get(config.USER_CONF_METADATA_BLUR_SENSITIVE))
            is (not initial_blur)
        )

        # VNDB 未登录：获取 Token 按钮、说明与错误就地显示
        get_token_btn = page.findChild(QObject, "vndbGetTokenButton")
        assert _wait_until(lambda: get_token_btn.property("visible") is True)
        _click(get_token_btn)
        assert opened_urls == [config.VNDB_TOKENS_URL]

        vndb_token_field = page.findChild(QObject, "vndbTokenField")
        vndb_submit_btn = page.findChild(QObject, "vndbSubmitButton")
        vndb_token_field.setProperty("text", "fake-token-never-logged")

        # 模拟登录失败 -> 就地显示错误
        accounts._vndb_error = "Invalid token"
        accounts._emit_vndb()
        err_text = page.findChild(QObject, "vndbErrorText")
        assert _wait_until(lambda: err_text.property("visible") is True)
        assert err_text.property("text") == "Invalid token"

        # 模拟登录成功 -> 清空输入框、显示用户名与退出按钮
        accounts._vndb_error = ""
        credentials.save_vndb_account(settings, token="tok-ok", user_id="u1", username="Alice")
        accounts.refresh()
        accounts.loggedIn.emit("vndb")
        assert _wait_until(lambda: vndb_token_field.property("text") == "")
        assert _wait_until(lambda: page.findChild(QObject, "vndbStatusBadge").property("text") == "Alice")
        assert page.findChild(QObject, "vndbLogoutButton").property("visible") is True

        # 退出登录走确认对话框
        _click(page.findChild(QObject, "vndbLogoutButton"))
        logout_dialog = win.findChild(QObject, "accountLogoutDialog")
        assert _wait_until(lambda: logout_dialog.property("opened") is True)
        _click(logout_dialog.findChild(QObject, "confirmAcceptButton"))
        assert _wait_until(lambda: accounts.vndbLoggedIn is False)
        assert _wait_until(lambda: get_token_btn.property("visible") is True)

        # Bangumi 网页登录不可用时禁用并说明原因
        bgm_btn = page.findChild(QObject, "bangumiWebLoginButton")
        bgm_desc = page.findChild(QObject, "bangumiDescriptionText")
        assert bgm_btn.property("enabled") is False
        assert "unavailable" in bgm_desc.property("text").lower()

        # 修改手填 Bangumi Token 后刷新 Accounts 状态
        manual_field = page.findChild(QObject, "bangumiTokenField")
        manual_field.setProperty("text", "manual-bgm-tok")
        manual_field.editingFinished.emit()
        assert _wait_until(lambda: accounts.bangumiUsesManualToken is True)
        assert _wait_until(lambda: page.findChild(QObject, "bangumiStatusBadge").property("text") == "Manual token")

        # 启用网页登录 -> 显示忙碌与取消
        monkeypatch.setattr(accounts._service, "bangumi_oauth_available", lambda: True)
        accounts._bangumi_busy = True
        accounts._emit_bangumi()
        assert _wait_until(lambda: page.findChild(QObject, "bangumiBusyRow").property("visible") is True)
        assert page.findChild(QObject, "bangumiCancelButton").property("visible") is True
        accounts._bangumi_busy = False
        accounts._emit_bangumi()

        # Bangumi OAuth 登录并需重新授权
        credentials.save_bangumi_oauth_account(
            settings,
            access_token="acc-1",
            refresh_token="ref-1",
            expires_at=9999999999,
            user_id="42",
            username="alice_bgm",
            nickname="AliceBGM",
            reauth_required=True,
        )
        accounts.refresh()
        assert _wait_until(lambda: page.findChild(QObject, "bangumiStatusBadge").property("text") == "Sign in required")
        assert "expired" in bgm_desc.property("text").lower()
        assert bgm_btn.property("visible") is True
        assert bgm_btn.property("enabled") is True

        # 正常已登录显示 bangumiDisplayName
        credentials.save_bangumi_oauth_account(
            settings,
            access_token="acc-1",
            refresh_token="ref-1",
            expires_at=9999999999,
            reauth_required=False,
        )
        accounts.refresh()
        assert _wait_until(lambda: page.findChild(QObject, "bangumiStatusBadge").property("text") == "AliceBGM")
        assert page.findChild(QObject, "bangumiLogoutButton").property("visible") is True
        assert vndb_submit_btn is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
        credentials.clear_vndb_account(settings)
        credentials.clear_bangumi_oauth_account(settings)
        accounts._vndb_error = ""
        accounts._bangumi_error = ""
        accounts._vndb_busy = False
        accounts._bangumi_busy = False
        accounts.refresh()


def test_library_complete_metadata_menu_and_confirm(qapp, qml_engine, qml_create, shell_fakes, monkeypatch):
    auto_match = shell_fakes["auto_match"]
    called = []
    monkeypatch.setattr(auto_match._service, "complete_library_source", lambda src: (called.append(src) or 0))

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(win)
        win.requestActivate()
        assert QTest.qWaitForWindowActive(win)

        filter_btn = win.findChild(QObject, "filterButton")
        _click(filter_btn)
        popover = win.findChild(QObject, "filterPopover")
        assert _wait_until(lambda: popover.property("opened") is True)

        complete_btn = popover.findChild(QObject, "popoverCompleteVndbButton")
        assert complete_btn is not None
        assert complete_btn.property("enabled") is True

        # 点击后打开确认对话框，确认后调用 completeLibrarySource("vndb")，返回 0 时提示 Toast
        complete_btn.clicked.emit()
        dialog = win.findChild(QObject, "completeLibraryDialog")
        assert _wait_until(lambda: dialog.property("opened") is True)
        _click(dialog.findChild(QObject, "confirmAcceptButton"))
        assert _wait_until(lambda: called == ["vndb"])
        toast = win.findChild(QObject, "globalToast")
        assert _wait_until(lambda: int(toast.property("count") or 0) >= 1)

        def _toast_has_text(target: str) -> bool:
            stack = [toast]
            while stack:
                item = stack.pop()
                txt = item.property("text")
                if txt and target in str(txt).lower():
                    return True
                if hasattr(item, "childItems"):
                    stack.extend(item.childItems())
            return False

        assert _wait_until(lambda: _toast_has_text("no games"))

        # 运行中入口禁用
        auto_match._on_running_changed(True)
        assert _wait_until(lambda: complete_btn.property("enabled") is False)
        auto_match._on_running_changed(False)
        assert _wait_until(lambda: complete_btn.property("enabled") is True)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
        auto_match._on_running_changed(False)


def test_metadata_match_precision_slider_commits_on_release_and_keyboard(
    qapp, qml_engine, qml_create, shell_fakes
):
    from services.settings_service import SettingsService

    settings = SettingsManager()
    SettingsService.write(settings, "metadata.match_precision", 85)
    meta_vm = qml_engine.singletonInstance("vnmanager.app", "MetadataSettings")
    assert meta_vm is not None

    warnings: list[str] = []
    conn = qml_engine.warnings.connect(lambda ws: warnings.extend(str(w) for w in ws))
    try:
        win, page = _open_metadata_settings(qml_create, shell_fakes)
        slider = page.findChild(QObject, "metadataMatchPrecisionSlider")
        value_label = page.findChild(QObject, "metadataMatchPrecisionValue")
        assert slider is not None
        assert value_label is not None
        assert int(round(slider.property("value"))) == 85
        assert value_label.property("text") == "85%"

        # 字段优先级分组已移除
        assert page.findChild(QObject, "resetMetadataPrioritiesButton") is None

        # 拖动中只更新显示，不写入设置
        slider.forceActiveFocus()
        page_flick = slider.parentItem()
        while page_flick is not None and page_flick.property("contentY") is None:
            page_flick = page_flick.parentItem()
        assert page_flick is not None
        offset = slider.mapToItem(page_flick, QPointF(0, 0)).y() - page_flick.height() / 2
        page_flick.setProperty("contentY", page_flick.property("contentY") + offset)
        QTest.qWait(50)

        def at(ratio):
            return slider.mapToScene(QPointF(slider.width() * ratio, slider.height() / 2)).toPoint()

        QTest.mousePress(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0.5))
        QTest.mouseMove(win, at(0.35))
        QTest.mouseMove(win, at(0.2))
        assert slider.property("pressed") is True
        dragged = round(slider.property("value"))
        assert 70 < dragged < 85
        assert value_label.property("text") == f"{dragged}%"
        assert SettingsService.read(settings, "metadata.match_precision") == 85

        # 松手后写入设置
        QTest.mouseRelease(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(0.2))
        saved = SettingsService.read(settings, "metadata.match_precision")
        assert saved == round(slider.property("value")) and 70 < saved < 85

        # 外部值变化后滑块仍同步（绑定未失效）
        meta_vm.matchPrecision = 92
        assert _wait_until(lambda: int(round(slider.property("value"))) == 92)
        assert value_label.property("text") == "92%"

        # 键盘调节也能保存
        slider.forceActiveFocus()
        QTest.keyClick(win, Qt.Key.Key_Left)
        assert SettingsService.read(settings, "metadata.match_precision") == 91
        assert value_label.property("text") == "91%"
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)

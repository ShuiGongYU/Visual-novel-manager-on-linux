import time

from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.settings_manager import SettingsManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _open_settings(qml_create, main_nav):
    win = qml_create(QML_DIR / "Main.qml")
    assert QTest.qWaitForWindowExposed(win)
    win.requestActivate()
    assert QTest.qWaitForWindowActive(win)
    main_nav.activate("settings")
    assert _wait_until(lambda: win.findChild(QObject, "settingsPage") is not None)
    return win


def _goto(win, nav, page_id, object_name):
    nav.activate(page_id)
    assert _wait_until(lambda: win.findChild(QObject, object_name) is not None)
    return win.findChild(QObject, object_name)


def _find_item(root, object_name):
    """按可视层级查找；Repeater 生成的项不在 QObject 子树里。"""
    stack = [root]
    while stack:
        item = stack.pop()
        if item.objectName() == object_name:
            return item
        stack.extend(item.childItems())
    return None


def _toggle(control):
    QMetaObject.invokeMethod(control, "click")


def _saved(parent, child=None):
    value = SettingsManager().get(parent)
    return value if child is None else (value or {}).get(child)


def test_six_settings_pages_load_without_warnings(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["settings_nav"]
    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win = _open_settings(qml_create, shell_fakes["nav"])
        for page_id, object_name in (
            ("settings.general", "generalSettingsPage"),
            ("settings.timetracker", "timetrackerSettingsPage"),
            ("settings.savedata", "savedataSettingsPage"),
            ("settings.emulation", "emulationSettingsPage"),
            ("settings.system_info", "systemInfoSettingsPage"),
            ("settings.about", "aboutSettingsPage"),
        ):
            page = _goto(win, nav, page_id, object_name)
            assert page is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_general_page_writes_settings_theme_and_restart_prompts(
    qapp, qml_engine, qml_create, shell_fakes, qml_theme_controller, monkeypatch
):
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    nav = shell_fakes["settings_nav"]
    app_settings = shell_fakes["app_settings"]
    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win = _open_settings(qml_create, shell_fakes["nav"])
        page = _goto(win, nav, "settings.general", "generalSettingsPage")

        dpi = page.findChild(QObject, "autoDpiSwitch")
        assert dpi.property("checked") is False
        _toggle(dpi)
        assert _wait_until(lambda: _saved(config.USER_CONF_AUTO_DPI_UTILITIES) is True)
        assert dpi.property("checked") is True

        # 画面增强：开启 Gamescope 并展开高级后，文本框失焦提交写盘
        tool_seg = page.findChild(QObject, "DisplayToolSegmented")
        tool_seg.activated.emit(1)
        assert _wait_until(lambda: _saved(config.USER_CONF_GAMESCOPE_ENABLED) is True)
        adv_toggle = page.findChild(QObject, "DisplayAdvancedToggle")
        _toggle(adv_toggle)
        params = page.findChild(QObject, "DisplayParamsField")
        params.setProperty("text", "-W 1280")
        params.editingFinished.emit()
        assert _wait_until(lambda: _saved(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1280")

        # 日志级别、Theme 与强调色走专用路径
        level = page.findChild(QObject, "logLevelCombo")
        level.activated.emit(0)
        assert _wait_until(lambda: _saved(config.USER_CONF_LOG_LEVEL) == "DEBUG")

        theme_seg = page.findChild(QObject, "themeModeSegmented")
        theme_seg.activated.emit(2)
        assert _wait_until(lambda: qml_theme_controller.mode == "dark")
        swatch = _find_item(page, "accentSwatch_purple")
        QMetaObject.invokeMethod(swatch, "click")
        assert _wait_until(lambda: qml_theme_controller.accent == "purple")

        # 语言与缩放变化后弹重启提示
        notice = win.findChild(QObject, "settingsNoticeDialog")
        assert notice.property("opened") is False
        page.findChild(QObject, "uiZoomCombo").activated.emit(5)
        assert _wait_until(lambda: notice.property("opened") is True)
        assert _saved(config.USER_CONF_UI_ZOOM) == 1.25
        assert "restarting" in notice.property("message")

        # 游戏运行时目录输入被锁定，说明文字替换
        pm = app_settings._process_manager
        prefixes_field = page.findChild(QObject, "directoriesNote")
        assert "locked" not in prefixes_field.property("text")
        pm.active_runners["Running"] = object()
        pm.game_started.emit("Running")
        try:
            assert _wait_until(lambda: "locked" in prefixes_field.property("text"))
        finally:
            pm.active_runners.clear()
            pm.game_stopped.emit("Running")
        assert _wait_until(lambda: "locked" not in prefixes_field.property("text"))

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_general_page_display_params_follow_switches(qapp, qml_create, shell_fakes, monkeypatch):
    opened = []
    monkeypatch.setattr(
        "viewmodels.app_settings_vm.DesktopService.open_url", staticmethod(lambda url: opened.append(url))
    )
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", staticmethod(lambda: (1920, 1080)))
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", False)
    win = _open_settings(qml_create, shell_fakes["nav"])
    page = _goto(win, shell_fakes["settings_nav"], "settings.general", "generalSettingsPage")

    tool_seg = page.findChild(QObject, "DisplayToolSegmented")
    preset_seg = page.findChild(QObject, "DisplayPresetSegmented")
    download = page.findChild(QObject, "DisplayDownloadButton")
    adv_toggle = page.findChild(QObject, "DisplayAdvancedToggle")

    # 初始关闭：隐藏效果与高级、下载按钮
    assert preset_seg.property("visible") is False
    assert adv_toggle.property("visible") is False
    assert download.property("visible") is False

    # 选中已安装的 Gamescope：显示效果与高级，首次空参数套用全屏清晰
    tool_seg.activated.emit(1)
    assert _wait_until(lambda: preset_seg.property("visible") is True)
    assert _wait_until(lambda: _saved(config.USER_CONF_GAMESCOPE_ENABLED) is True)
    assert _saved(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1920 -H 1080 -f -F fsr"

    # 选中未安装的 linux-rt-upscaler：仅显示说明和下载按钮，不写入启用状态，不显示效果与高级
    tool_seg.activated.emit(2)
    assert _wait_until(lambda: download.property("visible") is True)
    assert preset_seg.property("visible") is False
    assert adv_toggle.property("visible") is False
    assert _saved(config.USER_CONF_RT_UPSCALER_ENABLED) is not True

    _toggle(download)
    assert opened == [config.RT_UPSCALER_DOWNLOAD_URL]

    # 切回关闭
    tool_seg.activated.emit(0)
    assert _wait_until(lambda: _saved(config.USER_CONF_GAMESCOPE_ENABLED) is False)
    assert preset_seg.property("visible") is False
    assert download.property("visible") is False


def test_display_segments_keep_following_state_after_click(qapp, qml_create, shell_fakes, monkeypatch):
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", staticmethod(lambda: (1920, 1080)))
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", True)
    app_settings = shell_fakes["app_settings"]
    win = _open_settings(qml_create, shell_fakes["nav"])
    page = _goto(win, shell_fakes["settings_nav"], "settings.general", "generalSettingsPage")
    tool_seg = page.findChild(QObject, "DisplayToolSegmented")
    preset_seg = page.findChild(QObject, "DisplayPresetSegmented")

    # 走控件自身的点击处理，覆盖点击后绑定仍有效
    def click(segmented, index):
        QMetaObject.invokeMethod(segmented, "_select", Q_ARG("QVariant", index))

    click(tool_seg, 1)
    assert _saved(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1920 -H 1080 -f -F fsr"
    click(preset_seg, 1)
    assert _saved(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1920 -H 1080 -f -F pixel"
    assert preset_seg.property("currentIndex") == 1
    app_settings.setValue(config.USER_CONF_GAMESCOPE_PARAMS, "-W 1280 --hdr-enabled")
    assert preset_seg.property("currentIndex") == 2

    click(tool_seg, 2)
    assert _saved(config.USER_CONF_GAMESCOPE_ENABLED) is False
    assert _saved(config.USER_CONF_RT_UPSCALER_PARAMS) == "-m fast -U lanczos"
    app_settings.setDisplayTool("gamescope")
    assert tool_seg.property("currentIndex") == 1
    assert _saved(config.USER_CONF_GAMESCOPE_PARAMS) == "-W 1280 --hdr-enabled"


def test_general_page_directory_change_asks_move_confirmation(
    qapp, qml_engine, qml_create, shell_fakes, tmp_path
):
    nav = shell_fakes["settings_nav"]
    old = tmp_path / "covers_old"
    new = tmp_path / "covers_new"
    old.mkdir()
    new.mkdir()
    (old / "a.png").write_bytes(b"x")
    SettingsManager().set(config.USER_CONF_COVERS_PATH, str(old))
    shell_fakes["app_settings"].revert(config.USER_CONF_COVERS_PATH)

    win = _open_settings(qml_create, shell_fakes["nav"])
    page = _goto(win, nav, "settings.general", "generalSettingsPage")
    dialog = page.findChild(QObject, "moveDirectoryDialog")

    QMetaObject.invokeMethod(page, "_askMove", Qt.ConnectionType.DirectConnection,
                             *_variant_args(config.USER_CONF_COVERS_PATH, str(new)))
    assert _wait_until(lambda: dialog.property("opened") is True)

    # 「Don't Move」只改设置不动文件
    alternate = dialog.findChild(QObject, "confirmAlternateButton")
    QMetaObject.invokeMethod(alternate, "click")
    assert _wait_until(lambda: _saved(config.USER_CONF_COVERS_PATH) == str(new))
    assert (old / "a.png").exists()

    # 「Move」同时迁移内容
    QMetaObject.invokeMethod(page, "_askMove", Qt.ConnectionType.DirectConnection,
                             *_variant_args(config.USER_CONF_COVERS_PATH, str(old)))
    assert _wait_until(lambda: dialog.property("opened") is True)
    accept = dialog.findChild(QObject, "confirmAcceptButton")
    QMetaObject.invokeMethod(accept, "click")
    assert _wait_until(lambda: _saved(config.USER_CONF_COVERS_PATH) == str(old))

    # 取消保持原值
    QMetaObject.invokeMethod(page, "_askMove", Qt.ConnectionType.DirectConnection,
                             *_variant_args(config.USER_CONF_COVERS_PATH, str(new)))
    assert _wait_until(lambda: dialog.property("opened") is True)
    QMetaObject.invokeMethod(dialog.findChild(QObject, "confirmCancelButton"), "click")
    assert _wait_until(lambda: dialog.property("opened") is False)
    assert _saved(config.USER_CONF_COVERS_PATH) == str(old)


def _variant_args(*values):
    return [Q_ARG("QVariant", value) for value in values]


def test_general_page_env_manager_opens_in_main_window(
    qapp, qml_engine, qml_create, shell_fakes
):
    nav = shell_fakes["settings_nav"]
    env = shell_fakes["env_var_manager"]

    win = _open_settings(qml_create, shell_fakes["nav"])
    page = _goto(win, nav, "settings.general", "generalSettingsPage")

    QMetaObject.invokeMethod(page.findChild(QObject, "manageEnvVarsButton"), "click")
    sheet = win.findChild(QObject, "envVarManagerSheet")
    assert _wait_until(lambda: sheet.property("opened") is True)

    env.close()
    assert _wait_until(lambda: sheet.property("opened") is False)

    # 游戏检查器发起的管理面板同样在主窗口内打开
    env.open()
    assert _wait_until(lambda: sheet.property("opened") is True)
    env.close()
    assert _wait_until(lambda: sheet.property("opened") is False)


def test_timetracker_page_dependents_follow_enable_switch(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["settings_nav"]
    win = _open_settings(qml_create, shell_fakes["nav"])
    page = _goto(win, nav, "settings.timetracker", "timetrackerSettingsPage")

    afk = page.findChild(QObject, "afkTimerSpin")
    sync = page.findChild(QObject, "trackingSyncSwitch")
    assert afk.property("enabled") is False

    _toggle(page.findChild(QObject, "timetrackingSwitch"))
    assert _wait_until(lambda: _saved(config.USER_CONF_TIMETRACKER, "timetracking") is True)
    assert _wait_until(lambda: afk.property("enabled") is True)
    # 未登录 Google Drive 时同步开关保持禁用
    assert sync.property("enabled") is False

    afk.setProperty("value", 15)
    afk.valueModified.emit()
    assert _wait_until(lambda: _saved(config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_AFK_TIMER) == 15)


def test_savedata_page_login_flow_and_manage_button(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["settings_nav"]
    gdrive = shell_fakes["gdrive_auth"]
    management = shell_fakes["savedata_management"]
    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        win = _open_settings(qml_create, shell_fakes["nav"])
        page = _goto(win, nav, "settings.savedata", "savedataSettingsPage")
        notice = win.findChild(QObject, "settingsNoticeDialog")
        sheet = win.findChild(QObject, "gdriveLoginSheet")

        manage = page.findChild(QObject, "manageSavedataButton")
        assert manage.property("enabled") is False
        _toggle(page.findChild(QObject, "savedataEnableSwitch"))
        assert _wait_until(lambda: _saved(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_ENABLED) is True)
        assert _wait_until(lambda: manage.property("enabled") is True)

        requested = []
        management.windowRequested.connect(lambda: requested.append(True))
        QMetaObject.invokeMethod(manage, "click")
        assert requested == [True]

        # 凭据为空：提示缺少凭据，不打开面板
        auth_btn = page.findChild(QObject, "gdriveAuthButton")
        QMetaObject.invokeMethod(auth_btn, "click")
        assert _wait_until(lambda: notice.property("opened") is True)
        assert notice.property("title") == "Missing Credentials"
        QMetaObject.invokeMethod(notice.findChild(QObject, "noticeOkButton"), "click")
        assert _wait_until(lambda: notice.property("opened") is False)
        assert sheet.property("opened") is False

        # 凭据输入框提交后登录，面板依次展示申请与设备码
        client_id = page.findChild(QObject, "gdriveClientIdField")
        client_id.setProperty("text", "cid")
        client_id.editingFinished.emit()
        client_secret = page.findChild(QObject, "gdriveClientSecretField")
        client_secret.setProperty("text", "sec")
        client_secret.editingFinished.emit()
        QMetaObject.invokeMethod(auth_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert gdrive.state == "requesting"

        worker = gdrive._worker
        worker.device_code_ready.emit({"user_code": "WXYZ-1234", "verification_url": "https://www.google.com/device"})
        code_text = sheet.findChild(QObject, "gdriveUserCode")
        assert _wait_until(lambda: code_text.property("text") == "WXYZ-1234")

        # 失败后留在面板内显示错误，关闭即取消
        worker.login_failed.emit("denied")
        assert _wait_until(lambda: gdrive.state == "error")
        QMetaObject.invokeMethod(sheet.findChild(QObject, "gdriveCancelButton"), "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert gdrive.visible is False

        # 取消后 Esc 等关闭路径同样让模型回到空闲
        QMetaObject.invokeMethod(auth_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is True)
        QMetaObject.invokeMethod(sheet, "close")
        assert _wait_until(lambda: gdrive.visible is False)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_emulation_system_info_and_about_pages(qapp, qml_engine, qml_create, shell_fakes):
    nav = shell_fakes["settings_nav"]
    about = shell_fakes["about"]
    system_info = shell_fakes["system_info"]
    win = _open_settings(qml_create, shell_fakes["nav"])

    page = _goto(win, nav, "settings.emulation", "emulationSettingsPage")
    field = page.findChild(QObject, "psx_pathField")
    field.setProperty("text", "/opt/duckstation")
    field.editingFinished.emit()
    assert _wait_until(
        lambda: _saved(config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PSX_PATH) == "/opt/duckstation"
    )
    # 非 flatpak 环境下内置开关禁用，自定义 RetroArch 路径可编辑
    assert page.findChild(QObject, "pc98PathField").property("enabled") is True

    info_page = _goto(win, nav, "settings.system_info", "systemInfoSettingsPage")
    assert _wait_until(lambda: _find_item(info_page, "systemInfoValue_os") is not None)
    os_row = _find_item(info_page, "systemInfoValue_os")
    assert os_row.property("text") == "…"
    for row in system_info._rows:
        if row["key"] == "os":
            row["value"] = "Arch Linux"
    system_info.rowsChanged.emit()
    assert _wait_until(lambda: _find_item(info_page, "systemInfoValue_os").property("text") == "Arch Linux")

    about_page = _goto(win, nav, "settings.about", "aboutSettingsPage")
    newer = about_page.findChild(QObject, "aboutNewerVersionButton")
    assert newer.property("visible") is False
    about._on_update_result("v99.0.0", "https://example.com/release")
    assert _wait_until(lambda: newer.property("visible") is True)
    assert "v99.0.0" in newer.property("text")
    about._newer_tag = ""
    about._newer_url = ""

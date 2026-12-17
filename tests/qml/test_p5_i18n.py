import time

from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.settings_manager import SettingsManager
from viewmodels.language_manager import LanguageManager


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _find_all_items(root, object_name_prefix: str = ""):
    items = []
    stack = [root]
    while stack:
        item = stack.pop()
        if not object_name_prefix or item.objectName().startswith(object_name_prefix):
            items.append(item)
        stack.extend(item.childItems())
    return items


def test_live_language_switch_updates_main_and_settings_windows_without_warnings(
    qapp, qml_engine, qml_create, shell_fakes
):
    lang_mgr = LanguageManager.get_instance()
    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)

        settings_win = qml_create(QML_DIR / "SettingsWindow.qml")
        assert QTest.qWaitForWindowExposed(settings_win)

        nav = shell_fakes["nav"]
        settings_nav = shell_fakes["settings_nav"]
        assert nav.currentTitle == "All Games"
        assert settings_nav.currentTitle == "General"

        # 通过 GeneralPage 的 languageCombo 切换到简体中文（index=2）
        general_page = settings_win.findChild(QObject, "generalSettingsPage")
        assert general_page is not None
        combo = general_page.findChild(QObject, "languageCombo")
        assert combo is not None

        langs = lang_mgr.languages
        zh_idx = next(i for i, item in enumerate(langs) if item["code"] == "zh_CN")
        combo.activated.emit(zh_idx)

        assert _wait_until(lambda: lang_mgr.code == "zh_CN")
        assert SettingsManager().get(config.USER_CONF_LANGUAGE) == "zh_CN"

        assert _wait_until(lambda: nav.currentTitle == "全部游戏")
        main_texts = {item["text"] for item in nav.navRailItems if "text" in item}
        assert {"全部游戏", "容器", "运行器", "统计"}.issubset(main_texts)

        assert _wait_until(lambda: settings_nav.currentTitle == "通用")
        settings_texts = {item["text"] for item in settings_nav.segmentedItems}
        assert {"通用", "时长统计", "存档", "模拟器", "系统信息", "关于"}.issubset(settings_texts)

        nav_titles = [
            it.property("text")
            for it in _find_all_items(main_win.contentItem())
            if it.property("text") in ("全部游戏", "容器", "运行器", "统计")
        ]
        assert "全部游戏" in nav_titles
        assert "容器" in nav_titles

        # 切回英文也立即恢复
        en_idx = next(i for i, item in enumerate(lang_mgr.languages) if item["code"] == "en")
        combo.activated.emit(en_idx)
        assert _wait_until(lambda: nav.currentTitle == "All Games")
        assert _wait_until(lambda: settings_nav.currentTitle == "General")
        assert warnings == []
    finally:
        lang_mgr.apply("en")
        qml_engine.warnings.disconnect(conn)

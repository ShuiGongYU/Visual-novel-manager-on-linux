from PySide6.QtCore import QCoreApplication, QLocale, QObject, Qt

from viewmodels.language_manager import LanguageManager
from viewmodels.navigation import NavigationModel, PageSpec
from viewmodels.savedata_management_vm import SavedataTableModel
from viewmodels.system_info_vm import SystemInfoModel


class _DummyEngine(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.retranslate_calls = 0

    def retranslate(self) -> None:
        self.retranslate_calls += 1


class _IdleWorker(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.results_ready = _SignalStub()
        self.finished = _SignalStub()

    def start(self) -> None:
        pass


class _SignalStub:
    def connect(self, _slot) -> None:
        pass


def test_apply_zh_cn_and_restore_english(qapp):
    mgr = LanguageManager.get_instance(qapp)
    try:
        mgr.apply("zh_CN")
        assert mgr.code == "zh_CN"
        assert QCoreApplication.translate("NavigationModel", "All Games") == "全部游戏"

        mgr.apply("en")
        assert mgr.code == "en"
        assert QCoreApplication.translate("NavigationModel", "All Games") == "All Games"
    finally:
        mgr.apply("en")


def test_system_language_follows_default_locale(qapp):
    mgr = LanguageManager.get_instance(qapp)
    original_locale = QLocale()
    try:
        QLocale.setDefault(QLocale("zh_CN"))
        mgr.apply("")
        assert mgr.code == ""
        assert QCoreApplication.translate("NavigationModel", "Settings") == "设置"

        QLocale.setDefault(QLocale("en_US"))
        mgr.apply("")
        assert QCoreApplication.translate("NavigationModel", "Settings") == "Settings"
    finally:
        QLocale.setDefault(original_locale)
        mgr.apply("en")


def test_missing_qm_directory_falls_back_gracefully(qapp, tmp_path):
    mgr = LanguageManager(
        app=qapp,
        locale_dir=tmp_path / "missing_locale",
        qt_translations_dir=tmp_path / "missing_qt",
    )
    try:
        mgr.apply("zh_CN")
        assert mgr.code == "zh_CN"
        assert QCoreApplication.translate("NavigationModel", "All Games") == "All Games"
    finally:
        mgr.apply("en")


def test_signals_engine_retranslate_and_viewmodel_live_refresh(qapp):
    mgr = LanguageManager.get_instance(qapp)
    engine = _DummyEngine()
    mgr.register_engine(engine)

    lang_changed = []
    langs_changed = []
    mgr.languageChanged.connect(lambda: lang_changed.append(True))
    mgr.languagesChanged.connect(lambda: langs_changed.append(True))

    nav = NavigationModel(
        [
            PageSpec("library", "All Games", "gamepad-2", "library", "pages/LibraryPage.qml"),
            PageSpec("settings.general", "General", "settings", "settings", "pages/settings/GeneralPage.qml"),
        ]
    )
    savedata_table = SavedataTableModel(has_prefix=True)
    header_changes = []
    savedata_table.headerDataChanged.connect(lambda ori, first, last: header_changes.append((ori, first, last)))
    sys_info = SystemInfoModel(worker_factory=_IdleWorker)

    try:
        mgr.apply("en")
        before_calls = engine.retranslate_calls
        assert nav.currentTitle == "All Games"
        assert savedata_table.headerData(0, Qt.Orientation.Horizontal) == "Game"
        assert savedata_table.headerData(2, Qt.Orientation.Horizontal) == "Prefix"
        assert sys_info.rows[0]["label"] == "VN Manager Version"

        mgr.apply("zh_CN")
        assert engine.retranslate_calls == before_calls + 1
        assert len(lang_changed) >= 2
        assert len(langs_changed) >= 2

        assert nav.currentTitle == "全部游戏"
        assert nav.navRailItems[0]["section"] == "游戏库"
        assert savedata_table.headerData(0, Qt.Orientation.Horizontal) == "游戏"
        assert savedata_table.headerData(2, Qt.Orientation.Horizontal) == "容器"
        assert len(header_changes) >= 1
        assert sys_info.rows[0]["label"] == "VN Manager 版本"
    finally:
        mgr.apply("en")

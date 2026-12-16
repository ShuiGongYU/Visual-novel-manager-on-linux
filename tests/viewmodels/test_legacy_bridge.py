from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QWidget

from viewmodels.legacy_bridge import LegacyBridge
from viewmodels.navigation import PageSpec


class _FakeLegacyWidget(QWidget):
    def __init__(self, tracker: list[str], tag: str):
        super().__init__()
        self.tracker = tracker
        self.tag = tag
        self.refresh_count = 0
        self.show_normal_count = 0
        self.raise_count = 0
        self.activate_count = 0

    def refresh_active_tab(self):
        self.refresh_count += 1

    def showNormal(self):
        self.show_normal_count += 1
        super().showNormal()

    def raise_(self):
        self.raise_count += 1
        super().raise_()

    def activateWindow(self):
        self.activate_count += 1
        super().activateWindow()


def _drain_deletes(qapp):
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def test_legacy_bridge_reuses_window_removes_on_close_and_close_all(qapp, tmp_path, monkeypatch):
    created: list[str] = []
    theme_updates: list[str] = []

    class _FakeThemeManager:
        def __init__(self, settings):
            self.settings = settings

        def update_theme(self):
            theme_updates.append("updated")

    monkeypatch.setattr("viewmodels.legacy_bridge.ThemeManager", _FakeThemeManager)

    specs = [
        PageSpec(
            "prefixes",
            "Prefixes",
            "layers",
            "manage",
            legacy_factory=lambda: (created.append("prefixes") or _FakeLegacyWidget(created, "prefixes")),
        ),
        PageSpec(
            "runners",
            "Runners",
            "cpu",
            "manage",
            legacy_factory=lambda: (created.append("runners") or _FakeLegacyWidget(created, "runners")),
        ),
    ]

    bridge = LegacyBridge(specs=specs, settings_file=tmp_path / "ui.ini")

    w1 = bridge.open("prefixes")
    assert w1 is not None
    assert created == ["prefixes"]
    assert theme_updates == ["updated"]
    assert w1.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose) is True
    assert w1.windowTitle() == "Prefixes"
    assert w1.size().width() == 1000
    assert w1.size().height() == 700
    assert w1.refresh_count == 1
    assert "prefixes" in bridge.windows

    # 同 id 再次打开应复用原窗口且不重复初始化主题
    w1_again = bridge.open("prefixes")
    assert w1_again is w1
    assert created == ["prefixes"]
    assert theme_updates == ["updated"]
    assert w1.show_normal_count == 1
    assert w1.raise_count == 1
    assert w1.activate_count == 1

    # 关闭后销毁信号应将其从字典移除
    w1.close()
    _drain_deletes(qapp)
    assert "prefixes" not in bridge.windows

    # 可重新创建新窗口
    w1_new = bridge.open("prefixes")
    w2 = bridge.open("runners")
    assert w1_new is not None and w2 is not None
    assert set(bridge.windows.keys()) == {"prefixes", "runners"}

    # close_all 关闭全部旧窗口
    bridge.close_all()
    _drain_deletes(qapp)
    assert bridge.windows == {}

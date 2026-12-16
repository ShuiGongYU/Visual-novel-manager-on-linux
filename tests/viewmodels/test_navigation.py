from pathlib import Path

from PySide6.QtCore import QUrl

from core.platform_profile import Feature, PlatformProfile
from viewmodels.navigation import NavigationModel, PageSpec


class _FakeBridge:
    def __init__(self):
        self.opened: list[str] = []

    def open(self, page_id: str) -> None:
        self.opened.append(page_id)


def _sample_specs():
    return [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec("prefixes", "Prefixes", "layers", "manage", feature=Feature.PREFIXES),
        PageSpec("runners", "Runners", "cpu", "manage", feature=Feature.RUNNERS),
        PageSpec("statistics", "Statistics", "chart-column", "manage"),
        PageSpec("settings.general", "General", "settings", "settings"),
        PageSpec("settings.emulation", "Emulation", "gamepad", "settings", feature=Feature.EMULATION),
    ]


def test_navigation_filters_by_feature_and_section(qapp, tmp_path):
    limited_platform = PlatformProfile("limited", frozenset({Feature.PREFIXES}))
    specs = _sample_specs()

    main_model = NavigationModel(
        specs,
        limited_platform,
        {"library", "manage"},
        qml_dir=tmp_path,
    )
    assert main_model.rowCount() == 3
    ids = [
        main_model.data(main_model.index(i, 0), NavigationModel.PageIdRole)
        for i in range(main_model.rowCount())
    ]
    assert ids == ["library", "prefixes", "statistics"]

    settings_model = NavigationModel(
        specs,
        limited_platform,
        {"settings"},
        qml_dir=tmp_path,
    )
    assert settings_model.rowCount() == 1
    assert settings_model.data(settings_model.index(0, 0), NavigationModel.PageIdRole) == "settings.general"


def test_navigation_roles_and_rail_items(qapp, tmp_path):
    platform = PlatformProfile("full", frozenset(Feature))
    model = NavigationModel(_sample_specs(), platform, {"library", "manage"}, qml_dir=tmp_path)

    roles = model.roleNames()
    assert set(roles.values()) == {b"pageId", b"title", b"icon", b"section", b"source", b"isLegacy"}

    idx0 = model.index(0, 0)
    assert model.data(idx0, NavigationModel.TitleRole) == "All Games"
    assert model.data(idx0, NavigationModel.IconRole) == "gamepad-2"
    assert model.data(idx0, NavigationModel.SectionRole) == "library"
    assert model.data(idx0, NavigationModel.IsLegacyRole) is False
    assert model.data(idx0, NavigationModel.SourceRole) == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LibraryPage.qml").resolve())
    )

    idx1 = model.index(1, 0)
    assert model.data(idx1, NavigationModel.IsLegacyRole) is True
    assert model.data(idx1, NavigationModel.SourceRole) == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LegacyPage.qml").resolve())
    )

    rail = model.navRailItems
    assert rail[0] == {"section": "Library"}
    assert rail[1]["pageId"] == "library"
    assert rail[2] == {"section": "Manage"}
    assert [item["pageId"] for item in rail if "pageId" in item] == [
        "library",
        "prefixes",
        "runners",
        "statistics",
    ]


def test_navigation_activate_updates_current_and_calls_bridge_for_legacy(qapp, tmp_path):
    platform = PlatformProfile("full", frozenset(Feature))
    bridge = _FakeBridge()
    model = NavigationModel(
        _sample_specs(),
        platform,
        {"library", "manage"},
        bridge=bridge,
        qml_dir=tmp_path,
    )

    page_id_events = []
    source_events = []
    legacy_events = []
    model.currentPageIdChanged.connect(lambda: page_id_events.append(model.currentPageId))
    model.currentSourceChanged.connect(lambda: source_events.append(model.currentSource))
    model.currentIsLegacyChanged.connect(lambda: legacy_events.append(model.currentIsLegacy))

    assert model.currentPageId == "library"
    assert model.currentIsLegacy is False
    assert model.currentSource == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LibraryPage.qml").resolve())
    )

    # 激活 QML 已迁移页不应调用 bridge
    model.activate("library")
    assert bridge.opened == []

    # 激活旧页面应切换状态并打开对应旧窗口
    model.activate("prefixes")
    assert model.currentPageId == "prefixes"
    assert model.currentIsLegacy is True
    assert model.currentSource == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LegacyPage.qml").resolve())
    )
    assert model.currentNavRailIndex == 3
    assert bridge.opened == ["prefixes"]
    assert page_id_events == ["prefixes"]
    assert len(source_events) == 1
    assert legacy_events == [True]

    # 再次激活同一旧页面仍应通知 bridge 唤起或重建窗口
    model.activate("prefixes")
    assert bridge.opened == ["prefixes", "prefixes"]

    # 未知页面 ID 应被忽略
    model.activate("nonexistent")
    assert model.currentPageId == "prefixes"

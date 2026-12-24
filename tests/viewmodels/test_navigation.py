
import logging

from PySide6.QtCore import QUrl

from core.platform_profile import Feature, PlatformProfile
from viewmodels.navigation import NavigationModel, PageSpec


def _sample_specs():
    return [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec("prefixes", "Prefixes", "layers", "manage", qml="pages/PrefixesPage.qml", feature=Feature.PREFIXES),
        PageSpec("runners", "Runners", "cpu", "manage", qml="pages/RunnersPage.qml", feature=Feature.RUNNERS),
        PageSpec("statistics", "Statistics", "chart-column", "manage", qml="pages/StatisticsPage.qml"),
        PageSpec("settings.general", "General", "settings", "settings", qml="pages/settings/GeneralPage.qml"),
        PageSpec("settings.emulation", "Emulation", "gamepad", "settings", qml="pages/settings/EmulationPage.qml", feature=Feature.EMULATION),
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


def test_navigation_skips_empty_qml_specs_with_warning(qapp, tmp_path, caplog):
    specs = [
        PageSpec("broken_none", "Broken", "bug", "manage", qml=None),
        PageSpec("broken_empty", "Broken2", "bug", "manage", qml=""),
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
    ]
    platform = PlatformProfile("full", frozenset(Feature))
    with caplog.at_level(logging.WARNING, logger="viewmodels.navigation"):
        model = NavigationModel(specs, platform, {"library", "manage"}, qml_dir=tmp_path)

    assert model.rowCount() == 1
    assert model.data(model.index(0, 0), NavigationModel.PageIdRole) == "library"
    assert len(caplog.records) == 2


def test_navigation_roles_rail_items_and_activate(qapp, tmp_path):
    platform = PlatformProfile("full", frozenset(Feature))
    model = NavigationModel(_sample_specs(), platform, {"library", "manage"}, qml_dir=tmp_path)

    roles = model.roleNames()
    assert set(roles.values()) == {b"pageId", b"title", b"icon", b"section", b"source"}

    idx0 = model.index(0, 0)
    assert model.data(idx0, NavigationModel.TitleRole) == "All Games"
    assert model.data(idx0, NavigationModel.IconRole) == "gamepad-2"
    assert model.data(idx0, NavigationModel.SectionRole) == "library"
    assert model.data(idx0, NavigationModel.SourceRole) == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LibraryPage.qml").resolve())
    )

    dock = model.dockItems
    assert [item["id"] for item in dock] == [
        "library",
        "prefixes",
        "runners",
        "statistics",
    ]
    assert dock[0]["title"] == "All Games"

    page_id_events = []
    source_events = []
    model.currentPageIdChanged.connect(lambda: page_id_events.append(model.currentPageId))
    model.currentSourceChanged.connect(lambda: source_events.append(model.currentSource))

    assert model.currentPageId == "library"
    assert model.currentSource == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "LibraryPage.qml").resolve())
    )

    model.activate("prefixes")
    assert model.currentPageId == "prefixes"
    assert model.currentSource == QUrl.fromLocalFile(
        str((tmp_path / "pages" / "PrefixesPage.qml").resolve())
    )
    assert model.currentIndex == 1
    assert page_id_events == ["prefixes"]
    assert len(source_events) == 1

    # 未知页面 ID 应被忽略
    model.activate("nonexistent")
    assert model.currentPageId == "prefixes"


def test_navigation_any_of_features(qapp, tmp_path):
    specs = [
        PageSpec("library", "All Games", "gamepad-2", "library", qml="pages/LibraryPage.qml"),
        PageSpec(
            "environment",
            "Environment",
            "layers",
            "manage",
            qml="pages/EnvironmentPage.qml",
            features=(Feature.PREFIXES, Feature.RUNNERS),
        ),
        PageSpec("statistics", "Statistics", "chart-column", "manage", qml="pages/StatisticsPage.qml"),
    ]
    for feats in (
        frozenset({Feature.PREFIXES}),
        frozenset({Feature.RUNNERS}),
        frozenset({Feature.PREFIXES, Feature.RUNNERS}),
    ):
        model = NavigationModel(specs, PlatformProfile("p", feats), {"library", "manage"}, qml_dir=tmp_path)
        assert [item["id"] for item in model.dockItems] == ["library", "environment", "statistics"]

    empty_model = NavigationModel(specs, PlatformProfile("none", frozenset()), {"library", "manage"}, qml_dir=tmp_path)
    assert [item["id"] for item in empty_model.dockItems] == ["library", "statistics"]

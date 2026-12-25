import json
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

import cli_controller as cli_controller_mod
from core import config
from core.game_manager import GameManager
from core.importing import GameSource, SourceRepository
from core.platform_profile import Feature, PlatformProfile
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.library_vm import LibraryViewModel


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _reset_singletons(monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)


def _proxy_names(vm: LibraryViewModel) -> list[str]:
    proxy = vm.model
    return [proxy.data(proxy.index(i, 0), proxy.sourceModel().NameRole) for i in range(proxy.rowCount())]


def _group_by_id(vm: LibraryViewModel, group_id: str):
    return next((g for g in vm.sidebarGroups if g["id"] == group_id), None)


def test_library_vm_flat_sorting_filtering_counts_and_folder_operations(qapp, tmp_path, monkeypatch):
    _reset_singletons(monkeypatch)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "wine-a": {"name": "wine-a", "type": "wine", "path": "/tmp/pa", "runner": "/tmp/r"},
                "proton-b": {"name": "proton-b", "type": "proton", "path": "/tmp/pb", "runner": "/tmp/r"},
            }
        ),
        encoding="utf-8",
    )
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Drama", "SciFi"])

    dir_a = tmp_path / "lib_a"
    dir_b = tmp_path / "lib_b"
    dir_a.mkdir()
    dir_b.mkdir()
    SourceRepository.upsert_source(GameSource(id="src-a", name="Library A", path=str(dir_a)))
    SourceRepository.upsert_source(GameSource(id="src-b", name="Library B", path=str(dir_b)))

    exe_1 = dir_a / "one.exe"
    exe_2 = dir_b / "two.exe"
    exe_1.write_bytes(b"1")
    exe_2.write_bytes(b"2")

    GameManager.add_game(str(exe_1), "Alpha", "wine-a", "v1")
    GameManager.update_game(
        "Alpha",
        {
            "status": "playing",
            "tags": ["Drama", "Extra"],
            "developers": ["Key", "Visual Arts"],
            "last_played": "2026-01-02 00:00:00",
        },
    )
    GameManager.add_game(str(exe_2), "Beta", "proton-b", "v2")
    GameManager.update_game(
        "Beta",
        {
            "status": "playing",
            "tags": ["Drama"],
            "developers": ["Type-Moon"],
            "last_played": "2026-01-03 00:00:00",
        },
    )
    GameManager.add_game("/games/c.exe", "Gamma", "wine-a", "v3")
    GameManager.update_game(
        "Gamma",
        {
            "status": "completed",
            "tags": ["SciFi"],
            "developers": ["Key"],
            "last_played": "2026-01-05 00:00:00",
        },
    )
    GameManager.add_game("/games/d.exe", "Delta", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game(
        "Delta",
        {
            "status": "not_started",
            "tags": [],
            "developers": [],
            "last_played": "",
        },
    )

    log_mgr = LogManager()
    log_a = log_mgr.get_log_name_from_path(GameManager.get_game("Alpha"))
    log_mgr.get_app_file(log_a).write_text(
        "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n"
        "2026-01-01 00:00:00;2026-01-01 02:00:00;2:00:00;2:00:00;one.exe;Alpha;ok;\n",
        encoding="utf-8",
    )

    vm = LibraryViewModel()

    # 游戏中出现的缺失标签 Extra 应自动补到 saved_labels 顺序表表尾
    assert SettingsManager().get(config.USER_CONF_SAVED_LABELS) == ["Drama", "SciFi", "Extra"]

    # 全部游戏改为平铺排序（默认 latest：Gamma -> Beta -> Alpha -> Delta）
    assert _proxy_names(vm) == ["Gamma", "Beta", "Alpha", "Delta"]

    vm.set_sort_key("playtime")
    assert SettingsManager().get(config.USER_CONF_SORT_BY_LIST) == "playtime"
    assert _proxy_names(vm) == ["Alpha", "Beta", "Delta", "Gamma"]

    vm.set_sort_key("name")
    assert _proxy_names(vm) == ["Alpha", "Beta", "Delta", "Gamma"]

    vm.set_sort_key("prefix")
    assert _proxy_names(vm) == ["Delta", "Beta", "Alpha", "Gamma"]

    # sidebarGroups 四组条目与计数（状态保留 0 项、目录含未分组、文件夹、开发商按计数降序）
    status_group = _group_by_id(vm, "status")
    assert status_group["expanded"] is True
    assert [(it["filterValue"], it["count"]) for it in status_group["items"]] == [
        ("not_started", 1),
        ("playing", 2),
        ("completed", 1),
        ("on_hold", 0),
    ]

    sources_group = _group_by_id(vm, "sources")
    assert sources_group["expanded"] is True
    assert [(it["filterKind"], it["filterValue"], it["count"]) for it in sources_group["items"]] == [
        ("source", "src-a", 1),
        ("source", "src-b", 1),
        ("ungrouped", "", 2),
    ]

    dev_group = _group_by_id(vm, "developers")
    assert dev_group["expanded"] is False
    assert [(it["filterValue"], it["count"]) for it in dev_group["items"]] == [
        ("Key", 2),
        ("Type-Moon", 1),
        ("Visual Arts", 1),
    ]

    # 分组折叠状态存 .ui.config
    vm.toggleGroupExpanded("sources")
    assert _group_by_id(vm, "sources")["expanded"] is False
    vm.setGroupExpanded("developers", True)
    assert _group_by_id(vm, "developers")["expanded"] is True

    # 筛选类型：status / source / ungrouped / developer / all
    vm.setFilter("status", "playing")
    assert set(_proxy_names(vm)) == {"Alpha", "Beta"}
    vm.setFilter("source", "src-a")
    assert _proxy_names(vm) == ["Alpha"]
    vm.setFilter("ungrouped")
    assert set(_proxy_names(vm)) == {"Gamma", "Delta"}
    vm.setFilter("developer", "Key")
    assert set(_proxy_names(vm)) == {"Alpha", "Gamma"}
    vm.setFilter("all")
    assert len(_proxy_names(vm)) == 4

    # 状态与标签数据写操作保留
    vm.setGameStatus("Delta", "on_hold")
    assert GameManager.get_game("Delta").status == "on_hold"
    vm.setGameStatus("Delta", "invalid")
    assert GameManager.get_game("Delta").status == "on_hold"

    vm.toggleGameTag("Alpha", "Drama")
    assert GameManager.get_game("Alpha").tags == ["Extra"]
    vm.toggleGameTag("Alpha", "Pure")
    assert GameManager.get_game("Alpha").tags == ["Extra", "Pure"]
    assert SettingsManager().get(config.USER_CONF_SAVED_LABELS)[-1] == "Pure"

    vm.setGameTags("Beta", ["  ", "SciFi", "Drama", "SciFi"])
    assert GameManager.get_game("Beta").tags == ["SciFi", "Drama"]

    # 文件夹增删改、多归属、筛选与计数
    assert vm.createFolder("   ") == ""
    fid_1 = vm.createFolder("  Reading  ")
    fid_2 = vm.createFolder("Favorites")
    assert fid_1 != "" and fid_2 != ""
    assert vm.createFolder("Reading") == ""

    assert vm.toggleGameFolder("Alpha", fid_1) is True
    assert vm.addGameToFolder("Alpha", fid_2) is True
    assert vm.addGameToFolder("Alpha", fid_2) is False
    assert vm.toggleGameFolder("Gamma", fid_1) is True
    assert vm.foldersOfGame("Alpha") == [fid_1, fid_2]

    menu_state = vm.menuStateFor("Alpha")
    assert menu_state["folders"] == [fid_1, fid_2]
    assert [f["name"] for f in menu_state["allFolders"]] == ["Reading", "Favorites"]
    assert menu_state["isFavorite"] is False

    # 已移除 folder 筛选，传入旧类型应安全回退为 all
    vm.setFilter("folder", fid_1)
    assert vm.filterKind == "all"
    assert vm.filterValue == ""
    assert len(_proxy_names(vm)) == 4


def test_library_vm_hides_empty_developer_group_and_keeps_core_groups(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    GameManager.add_game("/games/a.exe", "OnlyGame", config.NATIVE_PREFIX_NAME, "")
    vm = LibraryViewModel()

    group_ids = [g["id"] for g in vm.sidebarGroups]
    assert group_ids == ["status", "sources"]
    status_items = vm.sidebarGroups[0]["items"]
    assert [(it["filterValue"], it["count"]) for it in status_items] == [
        ("not_started", 1),
        ("playing", 0),
        ("completed", 0),
        ("on_hold", 0),
    ]
    sources_items = vm.sidebarGroups[1]["items"]
    assert [(it["filterKind"], it["count"]) for it in sources_items] == [("ungrouped", 1)]


def test_first_launch_auto_transitions_status_to_playing_and_emits_games_changed(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    monkeypatch.setattr(SavedataManager, "try_auto_detect_savedata", staticmethod(lambda *_a: None))

    GameManager.add_game("/games/a.exe", "NovelA", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "NovelB", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("NovelB", {"status": "completed"})

    # 1. GameProcessManager 路径：not_started -> playing；已通关保持不变；同一次保存并发 gamesChanged
    pm = GameProcessManager.get_instance()
    vm = LibraryViewModel()
    pm_signals = []
    pm.gamesChanged.connect(lambda: pm_signals.append(True))

    pm._update_game_metadata("NovelA", object())
    card_a = GameManager.get_game("NovelA")
    assert card_a.status == "playing"
    assert card_a.last_played != ""
    assert len(pm_signals) == 1
    assert vm.selectedGame == {}
    vm.set_selected_name("NovelA")
    assert vm.selectedGame["status"] == "playing"

    pm._update_game_metadata("NovelB", object())
    card_b = GameManager.get_game("NovelB")
    assert card_b.status == "completed"
    assert card_b.last_played != ""
    assert len(pm_signals) == 2

    # 2. CliController 路径：not_started -> playing；已完成保持不变；并发 gamesChanged
    GameManager.add_game("/games/c.exe", "NovelC", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/d.exe", "NovelD", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("NovelD", {"status": "on_hold"})

    ctrl = cli_controller_mod.CliController()
    monkeypatch.setattr(ctrl, "_sync_after_exit", lambda *_a: None)
    ctrl_signals = []
    ctrl.gamesChanged.connect(lambda: ctrl_signals.append(True))

    ctrl.update_game("NovelC")
    card_c = GameManager.get_game("NovelC")
    assert card_c.status == "playing"
    assert card_c.last_played != ""
    assert len(ctrl_signals) == 1

    ctrl.update_game("NovelD")
    card_d = GameManager.get_game("NovelD")
    assert card_d.status == "on_hold"
    assert len(ctrl_signals) == 2

    # 防止 GameProcessManager 析构定时器干扰其它用例
    pm.monitor_timer.stop()
    assert isinstance(SimpleNamespace(ok=True), SimpleNamespace)


def test_library_vm_search_debounce_running_state_and_menu(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    GameManager.add_game("/games/a.exe", "Summer Pockets", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "")
    SettingsManager().set(config.USER_CONF_TIMETRACKER, {"timetracking": True})

    platform = PlatformProfile("partial", frozenset({Feature.PREFIXES}))
    vm = LibraryViewModel(platform=platform)
    assert vm.hasPrefixes is True
    assert vm.filteredCount == 2

    # 搜索防抖 150ms
    vm.set_search_text("summer")
    assert vm.filteredCount == 2
    assert _wait_until(lambda: vm.filteredCount == 1)
    assert _proxy_names(vm) == ["Summer Pockets"]

    vm.set_search_text("")
    assert _wait_until(lambda: vm.filteredCount == 2)

    # 选中与运行/追踪状态更新
    vm.set_selected_name("CLANNAD")
    pm = GameProcessManager.get_instance()
    pm.game_started.emit("CLANNAD")
    assert vm.selectedGame["isRunning"] is True
    assert vm.selectedGame["trackingActive"] is True
    assert vm.selectedGame["sessionTracked"] is False

    pm.tracking_updated.emit(
        "CLANNAD",
        {"session_length": "0:05:00", "session_playtime": "0:04:30", "total_playtime": "1:00:00"},
    )
    assert vm.selectedGame["sessionTracked"] is True
    assert vm.selectedGame["sessionLength"] == "0:05:00"
    assert vm.selectedGame["sessionPlaytime"] == "0:04:30"

    state = vm.menuStateFor("CLANNAD")
    assert state["advancedSupported"] is False
    assert state["steamSupported"] is False
    assert state["isWine"] is False
    assert state["status"] == "not_started"
    assert state["folders"] == []
    assert state["allFolders"] == []

    pm.game_stopped.emit("CLANNAD")
    assert vm.selectedGame["isRunning"] is False
    assert vm.selectedGame["trackingActive"] is False


def test_library_vm_folder_reorder_picker_and_pending_new_game(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    from viewmodels.collections_vm import CollectionsViewModel

    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/g.exe", "Gamma", config.NATIVE_PREFIX_NAME, "")

    lib = LibraryViewModel()
    vm = CollectionsViewModel(game_list_model=lib._list_model)
    f1 = vm.create("First")
    f2 = vm.create("Second")
    f3 = vm.create("Third")
    lib.addGameToFolder("Alpha", f1)
    vm.refresh()

    # 上移/下移禁用边界
    assert vm.moveCollection(f1, -1) is False
    assert vm.moveCollection(f1, 1) is True

    # 选择面板：预勾选、搜索过滤、切换与提交
    vm.openPicker(f1)
    picker = vm.pickerModel
    assert picker.rowCount() == 3
    assert picker.data(picker.index(0, 0), picker.CheckedRole) is True
    assert picker.data(picker.index(1, 0), picker.CheckedRole) is False

    vm.setPickerSearch("gam")
    assert picker.rowCount() == 1
    assert picker.data(picker.index(0, 0), picker.NameRole) == "Gamma"
    vm.togglePickerRow(0)
    vm.setPickerSearch("")
    assert picker.rowCount() == 3
    assert vm.commitPicker() is True
    assert lib.foldersOfGame("Alpha") == [f1]
    assert lib.foldersOfGame("Gamma") == [f1]

    # 待归入收藏夹：新建保存自动加入；取消或清空不加入
    vm.setPendingNewGameCollection(f2)
    GameManager.add_game("/games/d.exe", "Delta", config.NATIVE_PREFIX_NAME, "")
    vm.onGameSaved("", "Delta")
    assert lib.foldersOfGame("Delta") == [f2]

    vm.setPendingNewGameCollection(f3)
    vm.clearPendingNewGameCollection()
    GameManager.add_game("/games/e.exe", "Epsilon", config.NATIVE_PREFIX_NAME, "")
    vm.onGameSaved("", "Epsilon")
    assert lib.foldersOfGame("Epsilon") == []


def test_library_vm_display_title_search_sort_and_subtitle(qapp, monkeypatch):
    from core.metadata.detail import GameDetail
    from core.metadata.detail_store import DetailStore
    from services.settings_service import SettingsService
    from viewmodels.game_list_model import GameListModel

    _reset_singletons(monkeypatch)
    store = DetailStore()
    d1 = store.save(
        "",
        GameDetail(
            source_values={
                "original_title": {"vndb": "サマポケ"},
                "cn_title": {"bangumi": "夏日口袋"},
                "en_title": {"vndb": "Summer Pockets"},
            }
        ),
    )
    d2 = store.save(
        "",
        GameDetail(
            source_values={
                "original_title": {"vndb": "クラナド"},
                "cn_title": {"bangumi": "团子大家族"},
                "en_title": {"vndb": "CLANNAD"},
            }
        ),
    )
    GameManager.add_game("/games/AlphaGame/run.exe", "AlphaGame", "wine-p", "v1")
    GameManager.update_game("AlphaGame", {"detail_id": d1, "developers": ["Key", "VisualArts"]})
    GameManager.add_game("/games/ZetaGame/run.exe", "ZetaGame", "wine-p", "v2")
    GameManager.update_game("ZetaGame", {"detail_id": d2, "developers": []})

    settings = SettingsManager()
    SettingsService.write(settings, "metadata.title_language", "zh")

    vm = LibraryViewModel()
    vm.refresh()
    model = vm.model
    alpha = vm._list_model.entry_by_name("AlphaGame")
    zeta = vm._list_model.entry_by_name("ZetaGame")
    assert alpha.display_name == "夏日口袋"
    assert alpha.subtitle == "Key, VisualArts"
    assert zeta.display_name == "团子大家族"
    assert zeta.subtitle == "wine-p"

    # 按名称排序使用显示标题（团子大家族 < 夏日口袋）
    vm.set_sort_key("name")
    assert _proxy_names(vm) == ["ZetaGame", "AlphaGame"]

    # 搜索同时匹配显示标题与内部 name
    vm.set_search_text("夏日")
    assert _wait_until(lambda: vm.filteredCount == 1)
    assert _proxy_names(vm) == ["AlphaGame"]
    vm.set_search_text("zetagame")
    assert _wait_until(lambda: vm.filteredCount == 1 and _proxy_names(vm) == ["ZetaGame"])
    vm.set_search_text("")
    assert _wait_until(lambda: vm.filteredCount == 2)

    # 切换标题语言为英文后立即刷新
    SettingsService.write(settings, "metadata.title_language", "en")
    vm.refresh()
    assert vm._list_model.entry_by_name("AlphaGame").display_name == "Summer Pockets"
    assert vm._list_model.entry_by_name("ZetaGame").display_name == "CLANNAD"
    assert _proxy_names(vm) == ["ZetaGame", "AlphaGame"]
    assert model.data(model.index(0, 0), GameListModel.DisplayNameRole) == "CLANNAD"
    vm.set_selected_name("AlphaGame")
    assert vm.selectedGame["displayName"] == "Summer Pockets"


@pytest.mark.parametrize(
    ("settings", "override", "expected"),
    [
        ({}, None, True),
        ({"autostart": False}, None, False),
        ({"autostart": False}, True, True),
        ({}, False, False),
    ],
)
def test_timetracker_autostart_defaults_on_and_respects_choice(settings, override, expected):
    card = SimpleNamespace(timetracker_autostart=override)
    assert GameProcessManager._should_autostart_timetracker(card, settings) is expected

import json
import time

from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from core.platform_profile import Feature, PlatformProfile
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


def test_library_vm_grouping_sorting_and_label_operations(qapp, tmp_path, monkeypatch):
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
    SettingsManager().set(config.USER_CONF_SAVED_LABELS, ["Playing", "Finished"])

    exe_1 = tmp_path / "one.exe"
    exe_2 = tmp_path / "two.exe"
    exe_1.write_bytes(b"1")
    exe_2.write_bytes(b"2")

    GameManager.add_game(str(exe_1), "Alpha", "wine-a", "v1")
    GameManager.update_game("Alpha", {"label": "Playing", "last_played": "2026-01-02 00:00:00"})
    GameManager.add_game(str(exe_2), "Beta", "proton-b", "v2")
    GameManager.update_game("Beta", {"label": "Playing", "last_played": "2026-01-03 00:00:00"})
    GameManager.add_game("/games/c.exe", "Gamma", "wine-a", "v3")
    GameManager.update_game("Gamma", {"label": "Finished", "last_played": "2026-01-05 00:00:00"})
    GameManager.add_game("/games/d.exe", "Delta", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Delta", {"label": "", "last_played": "2026-01-06 00:00:00"})

    log_mgr = LogManager()
    log_a = log_mgr.get_log_name_from_path(GameManager.get_game("Alpha"))
    log_mgr.get_app_file(log_a).write_text(
        "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n"
        "2026-01-01 00:00:00;2026-01-01 02:00:00;2:00:00;2:00:00;one.exe;Alpha;ok;\n",
        encoding="utf-8",
    )

    vm = LibraryViewModel()

    # 初始按名称排序缺失标签：Finished, Playing（与旧 _get_ordered_labels 一致），未分类恒在最后
    assert [item["name"] for item in vm.labels] == ["Finished", "Playing"]
    assert vm.showSections is True
    assert _proxy_names(vm) == ["Gamma", "Beta", "Alpha", "Delta"]

    # 移动标签顺序后重新排序
    vm.moveLabel("Playing", -1)
    assert [item["name"] for item in vm.labels] == ["Playing", "Finished"]
    assert _proxy_names(vm) == ["Beta", "Alpha", "Gamma", "Delta"]

    # 组内排序切换并持久化
    vm.set_sort_key("playtime")
    assert SettingsManager().get(config.USER_CONF_SORT_BY_LIST) == "playtime"
    assert _proxy_names(vm) == ["Alpha", "Beta", "Gamma", "Delta"]

    vm.set_sort_key("name")
    assert _proxy_names(vm) == ["Alpha", "Beta", "Gamma", "Delta"]

    vm.set_sort_key("prefix")
    assert _proxy_names(vm) == ["Beta", "Alpha", "Gamma", "Delta"]

    # 分段折叠持久化
    vm.toggleSection("Playing", False)
    assert SettingsManager().get("section_expanded_Playing") is False
    assert vm.labels[0]["expanded"] is False

    # 按标签筛选
    vm.set_label_filter("__none__")
    assert vm.showSections is False
    assert _proxy_names(vm) == ["Delta"]
    vm.set_label_filter("")

    # setGameLabel 切换语义（同类再点清除，异类覆盖）
    vm.setGameLabel("Alpha", "Playing")
    assert GameManager.get_game("Alpha").label == ""
    vm.setGameLabel("Alpha", "Finished")
    assert GameManager.get_game("Alpha").label == "Finished"

    # addLabel 去空白与去重
    assert vm.addLabel("   ") is False
    assert vm.addLabel("  Planned  ") is True
    assert vm.addLabel("Planned") is True
    assert "Planned" in [item["name"] for item in vm.labels]

    # deleteLabel 清理配置和游戏上的标签
    vm.deleteLabel("Finished")
    assert "Finished" not in SettingsManager().get(config.USER_CONF_SAVED_LABELS, [])
    assert GameManager.get_game("Alpha").label == ""
    assert GameManager.get_game("Gamma").label == ""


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

    pm.tracking_updated.emit(
        "CLANNAD",
        {"session_length": "0:05:00", "session_playtime": "0:04:30", "total_playtime": "1:00:00"},
    )
    assert vm.selectedGame["sessionLength"] == "0:05:00"
    assert vm.selectedGame["sessionPlaytime"] == "0:04:30"

    state = vm.menuStateFor("CLANNAD")
    assert state["advancedSupported"] is False
    assert state["steamSupported"] is False
    assert state["isWine"] is False

    pm.game_stopped.emit("CLANNAD")
    assert vm.selectedGame["isRunning"] is False
    assert vm.selectedGame["trackingActive"] is False

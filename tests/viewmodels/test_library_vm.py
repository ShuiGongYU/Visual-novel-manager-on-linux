import json
import time
from types import SimpleNamespace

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

    folders_group = _group_by_id(vm, "folders")
    assert folders_group["expanded"] is True
    assert folders_group["items"] == []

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

    vm.setFilter("folder", fid_1)
    assert set(_proxy_names(vm)) == {"Alpha", "Gamma"}
    assert vm.renameFolder(fid_1, "Currently Reading") is True
    assert _group_by_id(vm, "folders")["items"][0]["text"] == "Currently Reading"
    assert _group_by_id(vm, "folders")["items"][0]["count"] == 2

    # 取消勾选后计数与过滤结果同步更新
    assert vm.toggleGameFolder("Gamma", fid_1) is False
    assert _proxy_names(vm) == ["Alpha"]
    assert _group_by_id(vm, "folders")["items"][0]["count"] == 1

    # 删除当前选中的文件夹时回退到 all
    assert vm.deleteFolder(fid_1) is True
    assert vm.filterKind == "all"
    assert vm.filterValue == ""
    assert len(_proxy_names(vm)) == 4


def test_library_vm_hides_empty_developer_group_and_keeps_core_groups(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    GameManager.add_game("/games/a.exe", "OnlyGame", config.NATIVE_PREFIX_NAME, "")
    vm = LibraryViewModel()

    group_ids = [g["id"] for g in vm.sidebarGroups]
    assert group_ids == ["status", "sources", "folders"]
    status_items = vm.sidebarGroups[0]["items"]
    assert [(it["filterValue"], it["count"]) for it in status_items] == [
        ("not_started", 1),
        ("playing", 0),
        ("completed", 0),
        ("on_hold", 0),
    ]
    sources_items = vm.sidebarGroups[1]["items"]
    assert [(it["filterKind"], it["count"]) for it in sources_items] == [("ungrouped", 1)]
    assert vm.sidebarGroups[2]["items"] == []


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
    assert state["status"] == "not_started"
    assert state["folders"] == []
    assert state["allFolders"] == []

    pm.game_stopped.emit("CLANNAD")
    assert vm.selectedGame["isRunning"] is False
    assert vm.selectedGame["trackingActive"] is False


def test_library_vm_fill_developers_counts_dedup_error_and_single_game(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    workers = []

    class _FakeDevWorker(QObject):
        batch_finished = Signal(object)
        finished = Signal()

        def __init__(self, vndb_ids):
            super().__init__()
            self.vndb_ids = list(vndb_ids)
            self.started = False
            workers.append(self)

        def start(self):
            self.started = True

    monkeypatch.setattr("viewmodels.library_vm.VndbDevelopersBatchWorker", _FakeDevWorker)

    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.add_game("/games/b.exe", "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"developers": ["OldDev"]})
    GameManager.add_game("/games/c.exe", "MissingVNDB", config.NATIVE_PREFIX_NAME, "v999999")
    GameManager.update_game("MissingVNDB", {"developers": ["KeepMe"]})
    GameManager.add_game("/games/d.exe", "SgdbGame", config.NATIVE_PREFIX_NAME, "sgdb42")
    GameManager.add_game("/games/e.exe", "LocalGame", config.NATIVE_PREFIX_NAME, "")

    vm = LibraryViewModel()
    toasts = []
    vm.toastRequested.connect(lambda text, kind: toasts.append((text, kind)))

    # 运行中重复触发应被直接忽略
    vm.fillDevelopers()
    vm.fillDevelopers()
    assert len(workers) == 1
    assert vm.fillingDevelopers is True
    assert set(workers[0].vndb_ids) == {"v4", "v27448", "v999999"}

    # 仅更新查询到结果的游戏；无 VNDB ID 与未命中游戏计入跳过且不改原数据
    workers[0].batch_finished.emit(
        {
            "v4": ["Key", "Visual Arts"],
            "v27448": ["Frontwing", "Makura"],
        }
    )
    workers[0].finished.emit()
    assert vm.fillingDevelopers is False
    assert GameManager.get_game("CLANNAD").developers == ["Key", "Visual Arts"]
    assert GameManager.get_game("ATRI").developers == ["Frontwing", "Makura"]
    assert GameManager.get_game("MissingVNDB").developers == ["KeepMe"]
    assert toasts[-1] == ("Filled 2, skipped 3", "success")

    dev_group = _group_by_id(vm, "developers")
    assert dev_group is not None
    assert any(it["filterValue"] == "Key" and it["count"] == 1 for it in dev_group["items"])

    # 网络失败（None）只提示错误，不改动已有数据
    vm.fillDevelopers()
    assert len(workers) == 2
    workers[1].batch_finished.emit(None)
    workers[1].finished.emit()
    assert vm.fillingDevelopers is False
    assert GameManager.get_game("CLANNAD").developers == ["Key", "Visual Arts"]
    assert GameManager.get_game("MissingVNDB").developers == ["KeepMe"]
    assert toasts[-1][1] == "error"

    # 单游戏补全只请求该游戏 VNDB ID
    vm.fillGameDeveloper("CLANNAD")
    assert len(workers) == 3
    assert workers[2].vndb_ids == ["v4"]
    workers[2].batch_finished.emit({"v4": ["Key"]})
    workers[2].finished.emit()
    assert GameManager.get_game("CLANNAD").developers == ["Key"]
    assert toasts[-1] == ("Filled 1, skipped 0", "success")

    # 全无有效 VNDB ID 时不启动后台线程，直接报告跳过计数
    for name in ("CLANNAD", "ATRI", "MissingVNDB"):
        GameManager.update_game(name, {"vndb": ""})
    vm.fillDevelopers()
    assert len(workers) == 3
    assert toasts[-1] == ("Filled 0, skipped 5", "success")


def test_extract_cover_accent_color_and_fallbacks(tmp_path):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QColor, QImage
    from viewmodels.library_vm import _extract_cover_accent

    # 纯蓝渐变色封面应提取出偏蓝的不透明主色调
    blue_img = QImage(32, 32, QImage.Format.Format_RGBA8888)
    blue_img.fill(QColor("#2563EB"))
    blue_path = tmp_path / "blue.png"
    assert blue_img.save(str(blue_path))
    qurl = QUrl.fromLocalFile(str(blue_path))
    accent_from_qurl = _extract_cover_accent(qurl)
    assert accent_from_qurl.alpha() == 255
    assert accent_from_qurl.blue() > accent_from_qurl.red()
    accent = _extract_cover_accent(qurl.toString())
    assert accent == accent_from_qurl

    # 纯灰图与缺失文件应回退为透明色
    gray_img = QImage(16, 16, QImage.Format.Format_RGBA8888)
    gray_img.fill(QColor("#808080"))
    gray_path = tmp_path / "gray.png"
    assert gray_img.save(str(gray_path))
    assert _extract_cover_accent(str(gray_path)).alpha() == 0
    assert _extract_cover_accent(str(tmp_path / "missing.png")).alpha() == 0


def test_library_vm_folder_reorder_picker_and_pending_new_game(qapp, monkeypatch):
    _reset_singletons(monkeypatch)
    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/g.exe", "Gamma", config.NATIVE_PREFIX_NAME, "")

    vm = LibraryViewModel()
    f1 = vm.createFolder("First")
    f2 = vm.createFolder("Second")
    f3 = vm.createFolder("Third")
    vm.addGameToFolder("Alpha", f1)

    # 上移/下移禁用边界与重排
    items = _group_by_id(vm, "folders")["items"]
    assert [(it["filterValue"], it["canMoveUp"], it["canMoveDown"]) for it in items] == [
        (f1, False, True),
        (f2, True, True),
        (f3, True, False),
    ]
    assert vm.moveFolder(f1, -1) is False
    assert vm.moveFolder(f1, 1) is True
    assert [it["filterValue"] for it in _group_by_id(vm, "folders")["items"]] == [f2, f1, f3]
    assert vm.reorderFolder(f3, 0) is True
    assert [it["filterValue"] for it in _group_by_id(vm, "folders")["items"]] == [f3, f2, f1]

    # 选择面板：预勾选、搜索过滤、切换与提交
    vm.openFolderPicker(f1)
    picker = vm.folderPickerModel
    assert picker.rowCount() == 3
    assert picker.data(picker.index(0, 0), picker.CheckedRole) is True
    assert picker.data(picker.index(1, 0), picker.CheckedRole) is False

    vm.setFolderPickerSearch("gam")
    assert picker.rowCount() == 1
    assert picker.data(picker.index(0, 0), picker.NameRole) == "Gamma"
    vm.toggleFolderPickerRow(0)
    vm.setFolderPickerSearch("")
    assert picker.rowCount() == 3
    assert vm.commitFolderPicker() is True
    assert vm.foldersOfGame("Alpha") == [f1]
    assert vm.foldersOfGame("Gamma") == [f1]

    # 待归入文件夹：新建保存自动加入；取消或编辑模式不加入
    vm.setPendingNewGameFolder(f2)
    GameManager.add_game("/games/d.exe", "Delta", config.NATIVE_PREFIX_NAME, "")
    vm.onGameSaved("", "Delta")
    assert vm.foldersOfGame("Delta") == [f2]

    vm.setPendingNewGameFolder(f3)
    vm.clearPendingNewGameFolder()
    GameManager.add_game("/games/e.exe", "Epsilon", config.NATIVE_PREFIX_NAME, "")
    vm.onGameSaved("", "Epsilon")
    assert vm.foldersOfGame("Epsilon") == []


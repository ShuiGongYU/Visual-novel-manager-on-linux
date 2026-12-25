from datetime import date, datetime
import os
import time

from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from core.metadata.detail import CharacterInfo, DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
from core.timetracker.log_manager import LogManager
from services.profile_loader import ProfileLoadWorker
from viewmodels.habits_vm import HabitsViewModel
from viewmodels.language_manager import LanguageManager
from viewmodels.library_vm import LibraryViewModel
from viewmodels.profile_vm import ProfileViewModel
from viewmodels.stats_vm import StatsViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _seed_profile_library(tmp_path) -> tuple[DetailStore, str]:
    store = DetailStore()
    d_good = GameDetail(
        ratings={"vndb": 8.0},
        length_minutes=900,
        tags=[
            DetailTag(name="Mystery", category="cont"),
            DetailTag(name="Large Breasts", category="cont"),
            DetailTag(name="Plot Twist", category="cont", spoiler=1),
            DetailTag(name="ADV", category="tech"),
        ],
        characters=[CharacterInfo(name="Heroine", voice_actors=["Hanazawa"])],
    )
    d_plain = GameDetail(
        ratings={"vndb": 7.0},
        length_minutes=600,
        tags=[DetailTag(name="Slice of Life", category="cont")],
    )
    did1 = store.save("", d_good)
    did_plain = store.save("", d_plain)
    did_bad = store.new_id()
    (store.base_dir / f"{did_bad}.json").write_text("{corrupt json", encoding="utf-8")

    names = []
    for i in range(9):
        exe = tmp_path / f"g{i}.exe"
        exe.write_bytes(str(i).encode())
        name = f"Game {i}"
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "")
        detail_id = did1 if i < 5 else (did_bad if i == 5 else did_plain)
        GameManager.update_game(
            name,
            {
                "status": "completed" if i < 5 else "not_started",
                "my_rating": 7 if i < 2 else 0,
                "developers": ["Key"] if i < 3 else ["Nitro"],
                "detail_id": detail_id,
            },
        )
        names.append(name)
    return store, did1


def test_profile_worker_mtime_cache_and_corrupt_detail_skipped(qapp, tmp_path, monkeypatch):
    store, did1 = _seed_profile_library(tmp_path)
    load_calls = 0
    orig_load = store.load

    def _counting_load(did):
        nonlocal load_calls
        load_calls += 1
        return orig_load(did)

    monkeypatch.setattr(store, "load", _counting_load)

    cache = {}
    results = []
    w1 = ProfileLoadWorker(detail_store=store, detail_cache=cache)
    w1.insightsReady.connect(lambda ins, c: results.append((ins, c)))
    w1.start()
    assert w1.wait(2000)
    QTest.qWait(20)
    assert len(results) == 1
    first_calls = load_calls
    assert first_calls == 3  # did1 + did_bad + did_plain

    # mtime 未变，第二次不应再调用 store.load
    cache = results[0][1]
    ins1 = results[0][0]
    assert ins1.total_games == 9
    assert ins1.status_counts["not_started"] == 4  # 损坏详情的游戏仍计入状态

    w2 = ProfileLoadWorker(detail_store=store, detail_cache=cache)
    w2.insightsReady.connect(lambda ins, c: results.append((ins, c)))
    w2.start()
    assert w2.wait(2000)
    QTest.qWait(20)
    assert load_calls == first_calls

    # mtime 改变后重读
    p = store.base_dir / f"{did1}.json"
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    w3 = ProfileLoadWorker(detail_store=store, detail_cache=cache)
    w3.start()
    assert w3.wait(2000)
    QTest.qWait(20)
    assert load_calls == first_calls + 1


def test_library_vm_show_games_rename_sync_and_clear_on_switch(qapp, tmp_path):
    for n in ("Alpha", "Beta", "Gamma"):
        exe = tmp_path / f"{n}.exe"
        exe.write_bytes(n.encode())
        GameManager.add_game(str(exe), n, config.NATIVE_PREFIX_NAME, "")
    vm = LibraryViewModel()
    vm.set_search_text("Al")
    vm._apply_search()
    assert vm._proxy.rowCount() == 1

    # 空名单不动作
    vm.showGames("Empty", [])
    assert vm.filterKind == "all"

    vm.showGames("Group", ["Alpha", "Beta"])
    assert vm.searchText == ""
    assert vm.filterKind == "names"
    assert vm.filterValue == "Group"
    assert vm._proxy.rowCount() == 2

    # 同标题换名单仍刷新
    vm.showGames("Group", ["Gamma"])
    assert vm._proxy.rowCount() == 1

    # 改名同步保留在名单内
    GameManager.update_game("Gamma", {"name": "Gamma 2"})
    vm.onGameSaved("Gamma", "Gamma 2")
    assert vm._proxy.rowCount() == 1

    # 切走后清空集合
    vm.setFilter("all", "")
    assert vm._proxy.rowCount() == 3


def test_library_vm_profile_return_snapshot_and_clear(qapp, tmp_path):
    specs = (
        ("Alpha", "completed", ["Key"]),
        ("Beta", "playing", ["Nitro"]),
        ("Gamma", "not_started", ["Key"]),
    )
    for name, status, devs in specs:
        exe = tmp_path / f"{name}.exe"
        exe.write_bytes(name.encode())
        GameManager.add_game(str(exe), name, config.NATIVE_PREFIX_NAME, "")
        GameManager.update_game(name, {"status": status, "developers": devs})
    vm = LibraryViewModel()
    vm.setFilter("status", "playing")
    vm.set_search_text("Be")
    vm._apply_search()
    assert vm.filteredCount == 1
    assert vm.returnSource == ""

    # 空名单与无效筛选值不修改筛选也不记录来源
    assert vm.showGamesFrom("profile", "Empty", []) is False
    assert vm.openFilteredFrom("profile", "developer", "") is False
    assert vm.returnSource == ""
    assert (vm.filterKind, vm.filterValue, vm.searchText) == ("status", "playing", "Be")

    # 从画像按名单跳转：保存原筛选与搜索词，返回时完整恢复
    assert vm.showGamesFrom("profile", "Mystery", ["Alpha", "Gamma"]) is True
    assert vm.returnSource == "profile"
    assert (vm.filterKind, vm.filterValue, vm.searchText) == ("names", "Mystery", "")
    assert vm.filteredCount == 2

    # 跳转后在筛选列表内继续搜索，返回时仍恢复跳转前快照
    vm.set_search_text("Al")
    vm._apply_search()
    assert vm.filteredCount == 1

    assert vm.restoreReturnFilter() == "profile"
    assert vm.returnSource == ""
    assert (vm.filterKind, vm.filterValue, vm.searchText) == ("status", "playing", "Be")
    assert vm.filteredCount == 1
    assert vm.restoreReturnFilter() == ""

    # 从画像按常规筛选跳转，即使与当前筛选相同也激活返回入口
    vm.setFilter("developer", "Key")
    assert vm.openFilteredFrom("profile", "developer", "Key") is True
    assert vm.returnSource == "profile"
    assert vm.filteredCount == 2

    # 手动改筛选会取消返回入口并丢弃快照
    vm.setFilter("all", "")
    assert vm.returnSource == ""
    assert vm.restoreReturnFilter() == ""
    assert vm.filterKind == "all"

    # 离开页面时仅清除返回入口，不改动当前筛选
    assert vm.openFilteredFrom("profile", "developer", "Key") is True
    assert vm.returnSource == "profile"
    vm.clearReturnSource()
    assert vm.returnSource == ""
    assert (vm.filterKind, vm.filterValue) == ("developer", "Key")
    assert vm.restoreReturnFilter() == ""


def test_profile_reveal_before_jump_and_snapshot_dedup(qapp, tmp_path):
    store, _ = _seed_profile_library(tmp_path)
    vm = ProfileViewModel(detail_store=store)
    nav_games = []
    vm.navigateToGames.connect(lambda t, names: nav_games.append((t, names)))

    changed_hits = []
    vm.changed.connect(lambda: changed_hits.append(True))

    vm.setActive(True)
    assert _wait_until(lambda: vm.loaded is True)
    assert vm.hasHiddenTags is True
    assert vm.allHiddenRevealed is False
    assert len(changed_hits) == 1

    # 重复刷新但数据未变 -> 不重复发 changed
    vm.requestRefresh()
    assert _wait_until(lambda: vm._worker is None)
    assert len(changed_hits) == 1

    # 模糊标签第一次点击只揭示不跳转，第二次才跳转
    vm.clickTag("Large Breasts")
    assert nav_games == []
    vm.clickTag("Large Breasts")
    assert len(nav_games) == 1

    # 切换语言触发重算
    lang = LanguageManager.get_instance(qapp)
    try:
        lang.apply("zh_CN")
        assert "均分" in vm.ratingCompareText or "大众" in vm.ratingCompareText
    finally:
        lang.apply("en")


def test_profile_rows_open_exactly_the_games_they_count(qapp, tmp_path):
    store, _ = _seed_profile_library(tmp_path)
    vm = ProfileViewModel(detail_store=store)
    opened = []
    vm.navigateToGames.connect(lambda title, names: opened.append((title, names)))
    vm.setActive(True)
    assert _wait_until(lambda: vm.loaded)

    # 大众分落在 8 分，但自己没打过 8 分，点这一列不跳转
    vm.clickRatingColumn(7)
    assert opened == []
    vm.clickRatingColumn(6)
    vm.clickVoiceActor("Hanazawa")
    vm.clickBacklogBucket("known")
    vm.clickBacklogBucket("unknown")
    assert [sorted(names) for _, names in opened] == [
        ["Game 0", "Game 1"],
        [f"Game {i}" for i in range(5)],
        ["Game 6", "Game 7", "Game 8"],
        ["Game 5"],
    ]


def test_profile_refresh_requests_are_merged_and_renames_picked_up(qapp, tmp_path):
    store, _ = _seed_profile_library(tmp_path)
    vm = ProfileViewModel(detail_store=store)
    vm.requestRefresh()
    first = vm._worker
    vm.requestRefresh()
    vm.requestRefresh()
    # 线程已跑完但 finished 尚未送达时也不能另起一个
    assert first.wait(2000)
    vm.requestRefresh()
    assert vm._worker is first
    assert _wait_until(lambda: vm._worker is None and not vm._pending_reload)

    opened = []
    vm.navigateToGames.connect(lambda title, names: opened.extend(names))
    GameManager.update_game("Game 0", {"name": "Renamed"})
    vm.requestRefresh()
    assert _wait_until(lambda: vm._worker is None)
    vm.clickRatingColumn(6)
    assert sorted(opened) == ["Game 1", "Renamed"]


def test_habits_vm_reuses_stats_cache_and_popup_data(qapp, monkeypatch):
    lm = LogManager()
    today = date(2026, 12, 25)
    monkeypatch.setattr(HabitsViewModel, "_today", lambda self: today)
    monkeypatch.setattr(StatsViewModel, "_today", lambda self: today)
    lm.save_session(
        {
            "start": datetime(2026, 12, 24, 23, 0),
            "end": datetime(2026, 12, 25, 1, 0),
            "duration": 7200,
            "active_seconds": 7200,
            "active_time": 7200,
            "app": "night.exe_1",
            "title": "Night VN",
            "status": "OK",
            "tags": "",
        }
    )
    stats = StatsViewModel(log_manager=lm)
    habits = HabitsViewModel(stats_vm=stats)
    assert habits.hasData is True
    assert habits.openHour(23) is True
    assert habits.popupModel.rowCount() == 1
    assert habits.openHour(10) is False
    assert habits.latestNightValue == "01:00"
    assert habits.latestNightApp == "night.exe_1"


def test_single_day_streak_shows_one_date(qapp, monkeypatch):
    monkeypatch.setattr(HabitsViewModel, "_today", lambda self: date(2026, 12, 25))
    lm = LogManager()

    def _save(day: int) -> None:
        lm.save_session(
            {
                "start": datetime(2026, 12, day, 20, 0),
                "end": datetime(2026, 12, day, 21, 0),
                "duration": 3600,
                "active_seconds": 3600,
                "active_time": 3600,
                "app": "vn.exe_1",
                "title": "VN",
                "status": "OK",
                "tags": "",
            }
        )

    _save(10)
    habits = HabitsViewModel(stats_vm=StatsViewModel(log_manager=lm))
    assert "–" not in habits.streakDetail
    assert habits.openStreak() is True
    assert habits.popupTitle == habits.streakDetail

    _save(11)
    habits = HabitsViewModel(stats_vm=StatsViewModel(log_manager=lm))
    assert "–" in habits.streakDetail

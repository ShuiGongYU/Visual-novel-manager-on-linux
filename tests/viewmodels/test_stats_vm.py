from datetime import date, datetime, timedelta

from core import config
from core.game_manager import GameManager
from core.metadata.detail import GameDetail
from core.metadata.detail_store import DetailStore
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from services.settings_service import SettingsService
from viewmodels.game_list_model import GameListModel
from viewmodels.language_manager import LanguageManager
from viewmodels.stats_vm import StatsViewModel
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel


def _write_csv(lm: LogManager, app: str, rows: list[tuple[datetime, int, str]]) -> None:
    lines = ["Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags"]
    for start_dt, active_sec, title in rows:
        end_dt = start_dt + timedelta(seconds=active_sec)
        dur = lm.format_duration(active_sec)
        lines.append(
            f"{start_dt.strftime('%Y-%m-%d %H:%M:%S')};"
            f"{end_dt.strftime('%Y-%m-%d %H:%M:%S')};"
            f"{dur};{dur};{app};{title};Tracked;"
        )
    lm.get_app_file(app).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_stats_vm_overview_ranking_library_meta_and_drilldown(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    pm = GameProcessManager.get_instance()
    lm = LogManager()
    today = date(2026, 12, 25)
    monkeypatch.setattr(StatsViewModel, "_today", lambda self: today)

    # 创建游戏库条目并匹配封面
    exe_a = tmp_path / "clannad.exe"
    exe_a.write_bytes(b"123456")
    cover_a = config.COVERS_DIR / "clannad.png"
    cover_a.write_bytes(b"png")
    GameManager.add_game(str(exe_a), "CLANNAD Full Edition", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("CLANNAD Full Edition", {"cover_path": str(cover_a)})
    log_a = lm.get_log_name_from_path(GameManager.get_game("CLANNAD Full Edition"))

    _write_csv(
        lm,
        log_a,
        [
            (datetime(2025, 11, 1, 10, 0), 3600, "Raw Clannad — After Story"),
            (datetime(2026, 3, 1, 10, 0), 7200, "Raw Clannad — After Story"),
            (datetime(2026, 12, 16, 10, 0), 1800, "Raw Clannad — After Story"),  # 前 7 天周期
            (datetime(2026, 12, 24, 20, 0), 5400, "Raw Clannad — After Story"),
            (datetime(2026, 12, 25, 10, 0), 30, "Raw Clannad — After Story"),  # 零碎记录
        ],
    )
    # 额外 11 个应用测试默认 10 条截断与展开
    for i in range(1, 12):
        _write_csv(
            lm,
            f"other{i:02d}.exe_{i}",
            [(datetime(2026, 12, 23, 10, 0), i * 120, f"Other {i} — Ep")],
        )

    glm = GameListModel()
    glm.reload()
    entries = TrackingEntriesViewModel(log_manager=lm, process_manager=pm)
    vm = StatsViewModel(log_manager=lm, entries=entries, game_list_model=glm)

    assert vm.hasAnyData is True
    assert vm.hasPeriodData is True
    assert vm.rangeKey == "last7"
    assert len(vm.rangeOptions) == 4
    assert vm.compareText != ""
    assert vm.chart.hasData is True
    assert len(vm.chart.categories) == 7
    assert vm.chart.tooltip(6) == "Today · <1m"

    # 排行默认前 10 条，展开后 12 条，切范围收回
    assert vm.ranking.rowCount() == 10
    assert vm.hiddenRankingCount == 2
    vm.showAllRanking()
    assert vm.ranking.rowCount() == 12
    assert vm.hiddenRankingCount == 0

    vm.setRange("invalid_key")
    assert vm.rangeKey == "last7"
    vm.setRange("year")
    assert vm.rangeKey == "year"
    assert vm.ranking.rowCount() == 10
    assert vm.hiddenRankingCount == 2
    assert vm.compareText == ""

    # 名称优先级：游戏库名称 > 去后缀标题 > app 标识
    names = [vm.ranking.data(vm.ranking.index(r, 0), vm.ranking.NameRole) for r in range(vm.ranking.rowCount())]
    assert "CLANNAD Full Edition" in names
    assert "Other 11" in names

    # 封面 URL 匹配
    clannad_row = names.index("CLANNAD Full Edition")
    cover_url = vm.ranking.data(vm.ranking.index(clannad_row, 0), vm.ranking.CoverUrlRole)
    assert cover_url.toString().startswith("file://")

    # 切换范围与游戏库改名都只用缓存，不重读磁盘
    read_calls = 0
    orig_get_all = lm.get_all_sessions

    def _counting_get_all():
        nonlocal read_calls
        read_calls += 1
        return orig_get_all()

    monkeypatch.setattr(lm, "get_all_sessions", _counting_get_all)
    vm.setRange("all")
    chart_hits = []
    vm.chart.changed.connect(lambda: chart_hits.append(True))
    glm.reload()
    assert read_calls == 0

    # 数据未变时刷新不触发图表重绘
    vm.refresh()
    assert read_calls == 1
    assert chart_hits == []

    # 打开单游戏页、关闭时不清空数据
    vm.openGame(log_a)
    assert vm.gameOpened is True
    assert vm.gameName == "CLANNAD Full Edition"
    assert vm.gameTotalHours == 5
    assert vm.gameTotalMinutes == 0
    assert "4 sessions" in vm.gameSummaryText  # 不含 30 秒零碎记录
    assert len(vm.gameChart.categories) == 30

    vm.closeGame()
    assert vm.gameOpened is False
    assert vm.gameName == "CLANNAD Full Edition"

    # 停在总览时新增的记录，下钻后汇总与列表一致
    _write_csv(lm, "late.exe_1", [(datetime(2026, 12, 25, 9, 0), 3600, "Late")])
    vm.openGame("late.exe_1")
    assert vm.gameTotalHours == 1
    assert entries.sessions.rowCount() == 1

    # 删除日志文件后自动关闭单游戏页
    vm.openGame(log_a)
    assert vm.gameOpened is True
    entries.deleteLog()
    assert vm.gameOpened is False
    assert vm.gameTotalHours == 5


def test_stats_vm_uses_matched_title_for_known_games(qapp, tmp_path):
    exe = tmp_path / "backup" / "run.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"exe")
    detail_id = DetailStore().save("", GameDetail(source_values={"en_title": {"vndb": "Summer Pockets"}}))
    GameManager.add_game(str(exe), "backup", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("backup", {"detail_id": detail_id})
    SettingsService.write(SettingsManager(), "metadata.title_language", "en")

    lm = LogManager()
    now = datetime.now().replace(microsecond=0)
    _write_csv(lm, "run.exe_3", [(now - timedelta(hours=2), 3600, "Window")])
    _write_csv(lm, "other.exe_9", [(now - timedelta(hours=2), 1800, "Other")])

    # 独立实例与传入 GameListModel 均应使用匹配后的展示标题
    vm_standalone = StatsViewModel(log_manager=lm)
    names = [
        vm_standalone.ranking.data(vm_standalone.ranking.index(r, 0), vm_standalone.ranking.NameRole)
        for r in range(vm_standalone.ranking.rowCount())
    ]
    assert names == ["Summer Pockets", "Other"]
    vm_standalone.openGame("run.exe_3")
    assert vm_standalone.gameName == "Summer Pockets"

    glm = GameListModel()
    glm.reload()
    vm_with_list = StatsViewModel(log_manager=lm, game_list_model=glm)
    list_names = [
        vm_with_list.ranking.data(vm_with_list.ranking.index(r, 0), vm_with_list.ranking.NameRole)
        for r in range(vm_with_list.ranking.rowCount())
    ]
    assert list_names == ["Summer Pockets", "Other"]


def test_stats_vm_chinese_dates_on_language_switch(qapp, monkeypatch):
    lm = LogManager()
    today = date(2026, 12, 25)
    monkeypatch.setattr(StatsViewModel, "_today", lambda self: today)
    _write_csv(
        lm,
        "vn.exe_1",
        [
            (datetime(2026, 12, 24, 15, 0), 3780, "Summer Pockets"),
            (datetime(2026, 12, 20, 15, 0), 600, "Summer Pockets"),
            (datetime(2025, 12, 20, 15, 0), 7200, "Summer Pockets"),
        ],
    )
    vm = StatsViewModel(log_manager=lm)
    lang = LanguageManager.get_instance(qapp)
    try:
        lang.apply("zh_CN")
        assert vm.chart.tooltip(5) == "昨天 · 1 小时 3 分钟"
        assert vm.chart.tooltip(1) == "12月20日 · 10 分钟"
        assert vm.chart.tooltip(6) == "今天 · 没有游玩"
        assert vm.chart.labels[-1] == "今天"
        vm.setRange("year")
        assert vm.chart.labels[-1] == "12月"
        assert vm.chart.tooltip(11) == "2026年12月 · 1 小时 13 分钟"
        vm.setRange("all")
        assert vm.longestDateText == "2025年12月20日"
    finally:
        lang.apply("en")

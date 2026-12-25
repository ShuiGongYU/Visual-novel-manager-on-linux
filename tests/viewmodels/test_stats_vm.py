from datetime import datetime, timedelta
import json

from core import config
from core.game_manager import GameManager
from core.metadata.detail import GameDetail
from core.metadata.detail_store import DetailStore
from core.settings_manager import SettingsManager
from core.timetracker.log_manager import LogManager
from services.settings_service import SettingsService
from viewmodels.stats_vm import StatsViewModel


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


def test_stats_vm_individual_global_timeframes_top15_and_preserve_selection(qapp, monkeypatch):
    fixed_now = datetime(2026, 12, 17, 15, 0, 0)

    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now

    monkeypatch.setattr("core.timetracker.log_manager.datetime", _FixedDatetime)

    lm = LogManager()
    # app1 含今天、前两天、今年更早(>30天)以及去年记录，用于覆盖五个时间范围（含 Current Year 修复）
    _write_csv(
        lm,
        "clannad.exe_1",
        [
            (datetime(2025, 11, 1, 10, 0, 0), 3600, "CLANNAD — After Story"),
            (datetime(2026, 3, 1, 10, 0, 0), 7200, "CLANNAD — After Story"),
            (datetime(2026, 12, 15, 20, 0, 0), 5400, "CLANNAD — After Story"),
            (datetime(2026, 12, 17, 10, 0, 0), 1800, "CLANNAD — After Story"),
        ],
    )
    # 生成额外 16 个应用验证 Top 15、超长标题截断与反转顺序
    meta = {
        "clannad.exe_1": {"time": "2026-12-17T11:00:00", "last_title": "CLANNAD"},
    }
    for i in range(1, 17):
        app = f"app{i:02d}.exe_{i}"
        title = (
            "Very Long Visual Novel Title Exceeding Twenty Five Characters"
            if i == 16
            else f"Short Title {i}"
        )
        _write_csv(lm, app, [(datetime(2026, 12, 16, 10, 0, 0), i * 600, title)])
        meta[app] = {"time": f"2026-12-{16 - (i // 2):02d}T10:00:00", "last_title": title}
    config.LAST_PLAYED_METADATA.write_text(json.dumps(meta), encoding="utf-8")

    refreshed_entries = []
    vm = StatsViewModel(log_manager=lm, on_refresh_entries=lambda: refreshed_entries.append(True))

    # 验证单游戏统计与 LogManager 计算一致
    total_sec, daily_map = lm.get_stats_for_app(vm.apps[0])
    assert vm.apps[0] == "CLANNAD - clannad.exe_1"
    assert vm.totalText == f"Total Playtime: {int(total_sec // 3600)}h {int((total_sec % 3600) // 60)}m"
    assert vm.hasDailyData is True
    assert vm.dailyLabels == [d.strftime("%b %d") for d in sorted(daily_map)]
    assert vm.dailyHours == [daily_map[d] for d in sorted(daily_map)]
    assert vm.dailyMax == max(daily_map.values()) * 1.15
    assert vm.dailyTooltip(2) == f"{datetime(2026, 12, 15).strftime('%b %d')}\n1h 30m"

    # 全局统计默认 last7，校验五个时间范围与 LogManager.get_global_summary 一致（Current Year 仅今年）
    assert vm.timeframe == "last7"
    for key, lm_arg in (
        ("today", "Today"),
        ("last7", "Last 7 Days"),
        ("last30", "Last 30 Days"),
        ("year", "Current Year"),
        ("all", "All Time"),
    ):
        vm.setTimeframe(key)
        expected = lm.get_global_summary(lm_arg)
        exp_sec = sum(item[1] for item in expected)
        assert vm.summaryText == f"Total time in period: {int(exp_sec // 3600)}h {int((exp_sec % 3600) // 60)}m"
        assert len(vm.globalLabels) == min(15, len(expected))
        # 降序：首项（图中最上方）最大
        assert vm.globalHours == sorted(vm.globalHours, reverse=True)

    # Current Year 与 All Time 差异验证：2025 年的 3600s 不应计入 Current Year
    vm.setTimeframe("year")
    year_summary = vm.summaryText
    vm.setTimeframe("all")
    all_summary = vm.summaryText
    assert year_summary != all_summary

    # 验证标签截断、去 " — " 后缀与 tooltip 保留完整标题
    assert "APP16.EXE_16 (Very Long Visual Novel...)" in vm.globalLabels
    idx_16 = vm.globalLabels.index("APP16.EXE_16 (Very Long Visual Novel...)")
    assert vm.globalTooltips[idx_16] == "APP16.EXE_16\nVery Long Visual Novel Title Exceeding Twenty Five Characters"
    assert "CLANNAD.EXE_1 (CLANNAD)" in vm.globalLabels

    # 选中非首项后刷新应按进程名维持选中并通知刷新记录
    target_idx = next(i for i, a in enumerate(vm.apps) if a.endswith("app05.exe_5"))
    vm.selectApp(target_idx)
    meta["app05.exe_5"]["time"] = "2026-12-17T14:00:00"
    config.LAST_PLAYED_METADATA.write_text(json.dumps(meta), encoding="utf-8")
    vm.refresh()
    assert vm.apps[vm.appIndex].endswith("app05.exe_5")
    assert len(refreshed_entries) >= 1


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
    config.LAST_PLAYED_METADATA.write_text(
        json.dumps(
            {
                "run.exe_3": {"time": "2026-12-17T11:00:00", "last_title": "Window"},
                "other.exe_9": {"time": "2026-12-16T11:00:00", "last_title": "Other"},
            }
        ),
        encoding="utf-8",
    )
    vm = StatsViewModel(log_manager=lm)
    assert vm.apps == ["Window - run.exe_3", "Other - other.exe_9"]
    assert vm.appLabels == ["Summer Pockets", "Other - other.exe_9"]
    assert vm.globalLabels == ["Summer Pockets", "OTHER.EXE_9 (Other)"]

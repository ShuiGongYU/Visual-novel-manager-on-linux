from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from viewmodels.tracking_entries_vm import SessionListModel, TrackingEntriesViewModel


def _write_sample_log(app: str, lines: list[str]) -> None:
    content = "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n" + "\n".join(lines) + "\n"
    LogManager().get_app_file(app).write_text(content, encoding="utf-8")


def test_tracking_entries_vm_fold_short_paging_edit_delete_and_lock(qapp, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    pm = GameProcessManager.get_instance()
    lm = LogManager()

    # 35 条正常记录 + 2 条零碎记录 + 1 条坏时间戳记录
    rows = []
    for i in range(1, 36):
        day = min(28, (i % 28) + 1)
        rows.append(
            f"2026-12-{day:02d} 10:{i % 60:02d}:00;2026-12-{day:02d} 11:{i % 60:02d}:00;1:00:00;0:50:00;beta.exe_2;Beta;Tracked;route1,main"
        )
    rows.append("2026-12-25 12:00:00;2026-12-25 12:00:20;0:00:20;0:00:20;beta.exe_2;Beta;Tracked;")
    rows.append("2026-12-25 13:00:00;2026-12-25 13:00:40;0:00:40;0:00:40;beta.exe_2;Beta;Tracked;")
    rows.append("bad-start;bad-end;0:05:00;0:05:00;beta.exe_2;Beta;Tracked;")
    _write_sample_log("beta.exe_2", rows)

    _write_sample_log(
        "short_only.exe_1",
        ["2026-12-25 09:00:00;2026-12-25 09:00:30;0:00:30;0:00:30;short_only.exe_1;Short;Tracked;"],
    )

    changed_hits = []
    errors = []
    vm = TrackingEntriesViewModel(log_manager=lm, process_manager=pm)
    vm.changed.connect(lambda: changed_hits.append(True))
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    vm.selectApp("beta.exe_2")
    assert vm.foldedShortCount == 2
    assert vm.showShort is False
    # 默认分页 30 条
    assert vm.sessions.rowCount() == 30
    assert vm.hiddenSessionCount == 6  # 35 正常 + 1 坏行 - 30

    # showMore 增加 30 条上限，且坏时间戳行仍在列表中
    vm.showMore()
    assert vm.sessions.rowCount() == 36
    assert vm.hiddenSessionCount == 0
    bad_idx = vm.sessions.index(0, 0)
    assert vm.sessions.data(bad_idx, SessionListModel.DayTextRole) == "bad-start"

    # 展开零碎记录
    vm.set_show_short(True)
    assert vm.sessions.rowCount() == 38

    # 增删改刷新时保留已展开数量与折叠状态
    vm.openAdd()
    assert vm.form.visible is True
    vm.form.set_active_time("invalid")
    vm.form.submit()
    assert vm.form.errorText != ""

    vm.form.set_start("2026-12-26 09:00:00")
    vm.form.set_end("2026-12-26 10:30:00")
    vm.form.set_active_time("1:00:00")
    vm.form.set_title("Beta Manual")
    vm.form.set_tags("manual")
    vm.form.submit()
    assert vm.form.visible is False
    assert vm.sessions.rowCount() == 39
    assert len(changed_hits) == 1

    # 再次打开同一应用时恢复默认分页与折叠
    vm.selectApp("beta.exe_2")
    assert vm.showShort is False
    assert vm.sessions.rowCount() == 30

    # 换应用时重置分页与折叠状态；只有零碎记录时直接展示不折叠
    vm.selectApp("short_only.exe_1")
    assert vm.showShort is False
    assert vm.foldedShortCount == 0
    assert vm.sessions.rowCount() == 1

    # addApp 校验失败发 errorOccurred；合法时选中
    assert vm.addApp("bad;app") == ""
    assert errors[-1][0] == "Invalid Game"
    assert vm.addApp("gamma.exe_3") == "gamma.exe_3"
    assert vm.currentApp == "gamma.exe_3"
    assert vm.canDeleteLog is False

    # 运行中锁定所有写操作
    pm.active_runners["SomeGame"] = object()
    pm.game_started.emit("SomeGame")
    assert vm.editable is False
    assert vm.lockReason == "Stop all running games to change tracking entries."
    vm.selectApp("short_only.exe_1")
    vm.openAdd()
    assert vm.form.visible is False
    vm.openEdit(0)
    assert vm.form.visible is False
    vm.select(0)
    vm.deleteSelected()
    vm.deleteLog()
    assert len(lm.get_sessions("short_only.exe_1")) == 1

    # 停止后可删除日志并清空 currentApp
    pm.active_runners.clear()
    pm.game_stopped.emit("SomeGame")
    vm.deleteLog()
    assert vm.currentApp == ""
    assert not lm.get_app_file("short_only.exe_1").exists()

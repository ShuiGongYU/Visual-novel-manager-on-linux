import json

from core import config
from core.timetracker.log_manager import LogManager
from services.game_process_manager import GameProcessManager
from viewmodels.tracking_entries_vm import TrackingEntriesViewModel


def _write_sample_log(app: str, lines: list[str]) -> None:
    content = "Timestamp_Start;Timestamp_End;Duration;ActiveTime;App;Title;Status;Tags\n" + "\n".join(lines) + "\n"
    LogManager().get_app_file(app).write_text(content, encoding="utf-8")


def test_tracking_entries_vm_app_order_add_edit_delete_and_running_lock(qapp, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    pm = GameProcessManager.get_instance()
    lm = LogManager()

    _write_sample_log(
        "beta.exe_2",
        [
            "2026-12-15 10:00:00;2026-12-15 11:00:00;1:00:00;0:50:00;beta.exe_2;Beta;Tracked;",
            "2026-12-16 12:00:00;2026-12-16 13:00:00;1:00:00;1:00:00;beta.exe_2;Beta;Tracked;route1",
        ],
    )
    _write_sample_log(
        "alpha.exe_1",
        [
            "2026-12-14 09:00:00;2026-12-14 10:00:00;1:00:00;0:45:00;alpha.exe_1;Alpha;Tracked;",
        ],
    )
    config.LAST_PLAYED_METADATA.write_text(
        json.dumps({"beta.exe_2": {"time": "2026-12-16T13:00:00", "last_title": "Beta"}}),
        encoding="utf-8",
    )

    changed_hits = []
    errors = []
    vm = TrackingEntriesViewModel(log_manager=lm, process_manager=pm)
    vm.changed.connect(lambda: changed_hits.append(True))
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    # 最近游玩排最前，其余按名称排序
    assert [it["app"] for it in vm.apps] == ["beta.exe_2", "alpha.exe_1"]
    assert vm.currentApp == "beta.exe_2"
    assert [d["day"] for d in vm.days] == ["2026-12-16", "2026-12-15"]
    assert vm.canDeleteLog is True

    # addApp 校验失败发 errorOccurred；合法时保留在列表中并选中
    assert vm.addApp("bad;app") == ""
    assert errors[-1][0] == "Invalid Game"
    assert vm.addApp("gamma.exe_3") == "gamma.exe_3"
    vm.refreshApps()
    assert vm.currentApp == "gamma.exe_3"
    assert vm.canDeleteLog is False

    # 新增单条手动记录：非法时间留表单行内 errorText，合法保存并触发 changed
    vm.openAdd()
    assert vm.form.visible is True
    vm.form.set_active_time("invalid")
    vm.form.submit()
    assert vm.form.errorText != ""
    assert vm.form.visible is True

    vm.form.set_start("2026-12-17 09:00:00")
    vm.form.set_end("2026-12-17 10:30:00")
    vm.form.set_active_time("1:00:00")
    vm.form.set_title("Gamma Story")
    vm.form.set_tags("manual")
    vm.form.submit()
    assert vm.form.visible is False
    assert vm.canDeleteLog is True
    assert len(changed_hits) == 1

    # 编辑单条记录并保持 CSV 其他字段写回
    vm.selectApp("beta.exe_2")
    vm.openEdit(1)
    assert vm.form.mode == "edit"
    assert vm.form.app == "beta.exe_2"
    vm.form.set_tags("edited_tag")
    vm.form.submit()
    assert vm.form.visible is False
    assert lm.get_sessions("beta.exe_2")[1]["Tags"] == "edited_tag"

    # 选中快照与磁盘不一致时 deleteSelected 报错且不删
    vm.select(0)
    raw = lm.get_app_file("beta.exe_2").read_text(encoding="utf-8")
    lm.get_app_file("beta.exe_2").write_text(raw.replace("Beta", "Modified"), encoding="utf-8")
    vm.deleteSelected()
    assert errors[-1] == ("Tracking Error", "The selected entry changed. Refresh the list and try again.")

    # 刷新后正常删除单条与整个日志文件
    vm.refreshApps()
    vm.select(0)
    vm.deleteSelected()
    assert len(lm.get_sessions("beta.exe_2")) == 1
    vm.deleteLog()
    assert not lm.get_app_file("beta.exe_2").exists()

    # 有游戏运行时拒绝所有写操作并暴露 lockReason
    pm.active_runners["SomeGame"] = object()
    pm.game_started.emit("SomeGame")
    assert vm.editable is False
    assert vm.lockReason == "Stop all running games to change tracking entries."

    vm.selectApp("alpha.exe_1")
    before_rows = lm.get_sessions("alpha.exe_1")
    vm.openAdd()
    assert vm.form.visible is False
    vm.openEdit(0)
    assert vm.form.visible is False
    vm.select(0)
    vm.deleteSelected()
    vm.deleteLog()
    assert lm.get_sessions("alpha.exe_1") == before_rows

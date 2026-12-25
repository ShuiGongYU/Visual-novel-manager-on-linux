import json
from types import SimpleNamespace

from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_logs_vm import GameLogs


def test_env_var_manager_filter_move_add_remove_and_save(qapp):
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [
            {"id": "a_id", "name": "Alpha Var", "key": "ALPHA", "value": "1", "req": "wine"},
            {"id": "b_id", "name": "Beta Var", "key": "BETA", "value": "2"},
        ],
    )
    SettingsManager().set(config.USER_CONF_GLOBAL_VARIABLES, {"a_id": True, "b_id": False})

    vm = EnvVarManagerModel()
    vm.open()
    assert vm.opened is True
    assert len(vm.rows) == 2
    assert vm.rows[0]["req"] == "wine"
    assert vm.rows[1]["req"] == "both"
    assert vm.rows[0]["global"] is True

    # 筛选时隐藏不匹配行并禁用上下移
    vm.set_filter_text("beta")
    assert vm.rows[0]["visible"] is False
    assert vm.rows[1]["visible"] is True
    vm.set_selected_index(1)
    assert vm.canMoveUp is False
    assert vm.canMoveDown is False

    # addRow 清空筛选、新增并选中
    vm.addRow()
    assert vm.filterText == ""
    assert len(vm.rows) == 3
    assert vm.selectedIndex == 2
    assert vm.rows[2]["name"] == "New Variable"
    assert vm.rows[2]["key"] == "KEY"
    assert vm.rows[2]["value"] == "1"
    assert vm.rows[2]["req"] == "both"
    assert vm.rows[2]["global"] is False

    # 上移与下移
    vm.moveUp()
    assert vm.selectedIndex == 1
    assert vm.rows[1]["name"] == "New Variable"
    vm.moveDown()
    assert vm.selectedIndex == 2
    assert vm.rows[2]["name"] == "New Variable"

    # key/value 为空的行在 save() 时过滤掉
    vm.setField(2, "key", "   ")
    new_vars, globals_map = vm.save()
    assert len(new_vars) == 2
    assert new_vars[0] == {"id": "alpha_var", "name": "Alpha Var", "key": "ALPHA", "value": "1", "req": "wine"}
    assert "req" not in new_vars[1]
    assert globals_map == {"alpha_var": True, "beta_var": False}

    # 删除选中
    vm.removeSelected()
    assert len(vm.rows) == 2

    # accept 持久化并关闭
    vm.accept()
    assert vm.opened is False
    assert len(SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, [])) == 2


def test_game_logs_memory_fallback_incremental_and_close(qapp, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    pm = GameProcessManager.get_instance()
    logs = GameLogs(process_manager=pm)

    resets = []
    appends = []
    logs.documentReset.connect(resets.append)
    logs.linesAppended.connect(lambda text, trim: appends.append((text, trim)))

    runner1_text = ["line 1"]
    runner1 = SimpleNamespace(get_full_log=lambda: "\n".join(runner1_text))
    pm.active_runners["CLANNAD"] = runner1

    logs.openGame("CLANNAD")
    assert logs.isMemoryFallback is True
    assert logs.runs[0]["label"] == "This run (memory only)"
    assert "\n".join(logs._lines) == "line 1"
    assert len(resets) == 1

    # 同一运行器增量增长走追加，不触发整段重置
    runner1_text.append("line 2")
    logs._poll_active()
    assert "\n".join(logs._lines) == "line 1\nline 2"
    assert len(resets) == 1
    assert appends == [("line 2", 0)]

    # 切换到新的活跃 runner 实例会重置为新实例内容
    runner2 = SimpleNamespace(get_full_log=lambda: "instance 2 start")
    pm.active_runners["CLANNAD"] = runner2
    logs._poll_active()
    assert "\n".join(logs._lines) == "instance 2 start"
    assert len(resets) == 2

    logs.closeGame()
    assert logs._timer.isActive() is False
    assert logs.gameName == ""
    assert logs.searchText == ""

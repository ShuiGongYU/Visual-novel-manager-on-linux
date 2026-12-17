import json
from types import SimpleNamespace

from core import config
from core.game_manager import GameManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.game_logs_vm import GameLogs
from viewmodels.import_vm import ImportViewModel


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


def test_import_view_model_load_error_suggestions_and_start(qapp, tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")

    console = ConsoleSession()
    vm = ImportViewModel(console=console)
    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    assert vm.openFile(bad.as_uri()) is False
    assert errors == [("Import Game", "Failed to read import file.")]
    assert vm.opened is False

    good = tmp_path / "export.json"
    good.write_text(
        json.dumps(
            {
                "game": {
                    "name": "CLANNAD",
                    "path": "/games/c.exe",
                    "vndb": "v4",
                    "envvar": {"WINEFSYNC": "1"},
                    "gamescope": {"enabled": "true", "parameters": "-W 1920"},
                },
                "prefix": {
                    "name": "wine-a",
                    "type": "wine",
                    "runner": "wine-10",
                    "fonts": True,
                },
            }
        ),
        encoding="utf-8",
    )
    assert vm.openFile(good.as_uri()) is True
    assert vm.name == "CLANNAD"
    assert any(r["label"] == "Gamescope" and r["value"] == "-W 1920" for r in vm.gameRows)
    assert any(r["label"] == "Fonts" and r["value"] == "Yes" for r in vm.prefixRows)

    # 选中补全回填 name 与 vndb
    vm.nameSuggestions._set_results(
        [{"title": "CLANNAD HD", "id": "v4", "thumbUrl": "", "data": {"id": "v4", "title": "CLANNAD HD"}}]
    )
    vm.applySuggestion(0)
    assert vm.name == "CLANNAD HD"

    # 校验失败写入 errorText
    GameManager.add_game("/games/other.exe", "CLANNAD HD", config.NATIVE_PREFIX_NAME, "")
    vm.startImport()
    assert "already exists" in vm.errorText

    # 改名后启动导入并完成后关闭面板且触发 importFinished
    finished = []
    vm.importFinished.connect(lambda: finished.append(True))
    vm.set_name("CLANNAD Imported")
    monkeypatch.setattr(
        "services.game_import_service.GameImportService.build_tasks",
        classmethod(lambda cls, q, gd, pd: ""),
    )
    vm.startImport()
    assert finished == [True]
    assert vm.opened is False


def test_game_logs_polling_and_new_instance_separator(qapp, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    pm = GameProcessManager.get_instance()
    logs = GameLogs(process_manager=pm)

    updated = []
    logs.logUpdated.connect(updated.append)

    runner1_text = ["line 1"]
    runner1 = SimpleNamespace(get_full_log=lambda: "\n".join(runner1_text))
    pm.active_runners["CLANNAD"] = runner1

    logs.watch("CLANNAD")
    assert logs.text("CLANNAD") == "line 1"

    runner1_text.append("line 2")
    logs._poll_one("CLANNAD")
    assert logs.text("CLANNAD") == "line 1\nline 2"
    assert updated.count("CLANNAD") >= 2

    # 切换到新的活跃 runner 实例，插入分隔符并保留历史日志
    runner2 = SimpleNamespace(get_full_log=lambda: "instance 2 start")
    pm.active_runners["CLANNAD"] = runner2
    logs._poll_one("CLANNAD")
    assert logs.text("CLANNAD") == "line 1\nline 2\n\n--- New Instance Started ---\n\ninstance 2 start"

    # 关闭后回退读取 runners_logs 字符串
    pm.active_runners.pop("CLANNAD")
    pm.runners_logs["CLANNAD"] = "final static log"
    logs._poll_one("CLANNAD")
    assert "--- New Instance Started ---" in logs.text("CLANNAD")
    assert logs.text("CLANNAD").endswith("final static log")

    logs.unwatch("CLANNAD")
    assert logs._timer.isActive() is False

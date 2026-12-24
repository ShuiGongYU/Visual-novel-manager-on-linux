import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

from core import config
from core.importing.bundle_parser import ConfigBundleParser
from core.launchers.launcher_wine_game import LauncherWineGame
from core.model.game_card import GameCard
from core.model.prefix import Prefix
from core.prefix_backup import clone_prefix, create_backup, restore_backup
from core.prefix_manager import PrefixManager
from core.prefix_runtime import MANAGED_ENV_KEYS, merge_layered_env
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.importing.environment_executor import EnvironmentExecutor
from services.prefix_service import PrefixService
from services.task_queue import TaskQueue
from viewmodels.console_vm import ConsoleSession
from viewmodels.env_var_manager_vm import EnvVarManagerModel
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def test_builtin_templates_loaded_from_assets_and_skip_corrupt(tmp_path, monkeypatch, caplog):
    assert config.IMPORT_TEMPLATES_DIR == config.BASE_DIR / "assets" / "game_import_jsons"
    templates = ConfigBundleParser.list_builtin_templates()
    ids = {t["id"] for t in templates}
    assert {"bgi", "kirikiri", "siglus", "minori", "nitroplus", "liarsoft"} <= ids

    kirikiri = next(t for t in templates if t["id"] == "kirikiri")
    assert kirikiri["runner_name"] == "GE-Proton10-34"
    assert kirikiri["fonts"] is True
    assert kirikiri["envvar"]["LANG"] == "ja_JP.UTF-8"

    # 损坏的模板文件应跳过并记录警告
    bad_dir = tmp_path / "tpls"
    bad_dir.mkdir()
    (bad_dir / "broken.json").write_text("{not valid", encoding="utf-8")
    (bad_dir / "ok.json").write_text(
        json.dumps({"game": {"name": "OK", "envvar": {"TZ": "Asia/Tokyo"}}, "prefix": {"name": "p", "runner": "GE-Proton10-1", "type": "proton", "fonts": True}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "IMPORT_TEMPLATES_DIR", bad_dir)
    with caplog.at_level("WARNING"):
        parsed = ConfigBundleParser.list_builtin_templates()
    assert len(parsed) == 1
    assert parsed[0]["id"] == "ok"
    assert any("broken.json" in r.message for r in caplog.records)


def test_prefix_editor_preset_autofill_missing_runner_and_missing_fonts(qapp):
    installed_wine = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    (installed_wine / "bin").mkdir(parents=True)
    (installed_wine / "bin" / "wine").touch()

    SettingsManager().set(config.USER_CONF_FONT_FOLDER, "")
    editor = PrefixEditorModel(console=ConsoleSession())
    editor.openCreate()
    assert editor.presetOptions[0] == "Custom"

    # 用户先填了容器名称，选中预设后不得覆盖
    editor.name = "MyKirikiri"
    kirikiri_idx = editor.presetOptions.index("Kirikiri")
    editor.presetIndex = kirikiri_idx
    assert editor.name == "MyKirikiri"
    assert "GE-Proton10-34" in editor.runnerOptions[editor.runnerIndex]
    assert "auto-download" in editor.runnerOptions[editor.runnerIndex].lower()
    assert editor.hasFontFolder is False
    assert editor.fontsChecked is True

    data = editor.get_data()
    assert data["download_runner"] == {
        "runner_type": "proton",
        "runner_name": "GE-Proton10-34",
    }
    assert set(data["codecs"].split()) == {"quartz2", "wmp11"}
    assert data["envvar"]["LANG"] == "ja_JP.UTF-8"

    # 改选已安装运行器后不再触发下载
    installed_idx = editor.runnerOptions.index("wine-10.0-amd64")
    editor.runnerIndex = installed_idx
    assert "download_runner" not in editor.get_data()
    assert editor.get_data()["fonts"] == ""

    # 切回 Custom 恢复默认并保留名称
    editor.presetIndex = 0
    assert editor.name == "MyKirikiri"
    assert editor.get_data()["envvar"] == {}


def test_prefix_editor_env_manager_and_runner_type_switch(qapp):
    wine = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    (wine / "bin").mkdir(parents=True)
    (wine / "bin" / "wine").touch()
    manager = EnvVarManagerModel()
    editor = PrefixEditorModel(console=ConsoleSession(), env_var_manager=manager)
    editor.openCreate()
    editor.presetIndex = editor.presetOptions.index("Minori")
    assert editor.get_data()["envvar"]["PROTON_USE_WINED3D"] == "1"

    # 改选 Wine 运行器后去掉 Proton 专用变量，其余保留
    editor.runnerIndex = editor.runnerOptions.index("wine-10.0-amd64")
    assert editor.get_data()["envvar"] == {"LANG": "ja_JP.UTF-8", "TZ": "Asia/Tokyo"}

    editor.openEnvVarManager()
    assert manager.opened is True
    manager.addRow()
    index = len(manager.rows) - 1
    manager.setField(index, "name", "Mine")
    manager.setField(index, "key", "MY_VAR")
    manager.setField(index, "value", "1")
    manager.accept()
    added = next(item for item in editor.envVars if item["key"] == "MY_VAR")
    editor.toggleEnvVar(added["id"])
    assert editor.get_data()["envvar"] == {
        "LANG": "ja_JP.UTF-8",
        "TZ": "Asia/Tokyo",
        "MY_VAR": "1",
    }


def test_plan_create_with_download_builds_prefix_with_resolved_runner(qapp, monkeypatch):
    resolved = config.PROTON_RUNNERS_DIR / "GE-Proton10-34"
    calls = []

    def _download(logger, runner_type, runner_name, shared, cancel_event=None):
        calls.append("download")

    def _extract(logger, runner_type, runner_name, shared, cancel_event=None):
        calls.append("extract")
        shared["actual_runner_path"] = resolved

    def _create(self, **kwargs):
        calls.append((kwargs["runner_path"], kwargs["runner_type"], kwargs["envvar"]))
        self.type = kwargs["runner_type"]
        return True

    monkeypatch.setattr(EnvironmentExecutor, "_task_download_runner", staticmethod(_download))
    monkeypatch.setattr(EnvironmentExecutor, "_task_extract_runner", staticmethod(_extract))
    monkeypatch.setattr(PrefixManager, "create_prefix", _create)

    q = TaskQueue()
    done = []
    q.finished_all.connect(lambda: done.append(True))
    PrefixService.plan_create(
        {
            "name": "dl-ok",
            "download_runner": {"runner_type": "proton", "runner_name": "GE-Proton10-34"},
            "envvar": {"LANG": "ja_JP.UTF-8"},
        },
        q,
    )
    q.start_queue()
    assert _wait_until(lambda: bool(done))
    assert calls == ["download", "extract", (str(resolved), "proton", {"LANG": "ja_JP.UTF-8"})]


def test_plan_create_downloads_runner_before_prefix_and_leaves_no_residue_on_failure(qapp, monkeypatch):
    def _fail_download(console_logger, runner_type, runner_name, shared_data, cancel_event=None):
        raise RuntimeError("network offline")

    monkeypatch.setattr(EnvironmentExecutor, "_task_download_runner", staticmethod(_fail_download))

    q = TaskQueue()
    failed = []
    q.failed.connect(failed.append)

    PrefixService.plan_create(
        {
            "name": "dl-fail-pfx",
            "runner_path": "",
            "download_runner": {"runner_type": "proton", "runner_name": "GE-Proton10-34"},
            "envvar": {"LANG": "ja_JP.UTF-8"},
        },
        q,
    )
    q.start_queue()
    assert _wait_until(lambda: len(failed) == 1)
    assert not (config.PREFIXES_DIR / "dl-fail-pfx").exists()
    assert PrefixManager.get_prefix_info("dl-fail-pfx") is None


def test_merge_layered_env_priority_and_managed_keys_protected():
    base = {"EXISTING": "1"}
    merged = merge_layered_env(
        base,
        global_env={"LANG": "en_US.UTF-8", "ONLY_GLOBAL": "g", "WINEPREFIX": "/evil"},
        prefix_env={"LANG": "ja_JP.UTF-8", "ONLY_PREFIX": "p", "WINE": "/evil/wine", "PROTONPATH": "/evil"},
        game_env={"LANG": "zh_CN.UTF-8", "ONLY_GAME": "m", "WINEARCH": "win64"},
    )
    assert merged["ONLY_GLOBAL"] == "g"
    assert merged["ONLY_PREFIX"] == "p"
    assert merged["ONLY_GAME"] == "m"
    assert merged["LANG"] == "zh_CN.UTF-8"
    # 游戏层沿用原有行为，可单独指定 WINEARCH
    assert merged["WINEARCH"] == "win64"
    for key in MANAGED_ENV_KEYS - {"WINEARCH"}:
        assert key not in merged


def test_launcher_four_entrypoints_apply_layered_env(monkeypatch):
    runner = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()
    pfx = config.PREFIXES_DIR / "env-p"
    pfx.mkdir(parents=True)

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "env-p": {
                    "name": "env-p",
                    "path": str(pfx),
                    "runner": str(runner),
                    "type": "wine",
                    "envvar": {
                        "LANG": "ja_JP.UTF-8",
                        "PREFIX_ONLY": "1",
                        "WINEPREFIX": "/hijack",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [
            {"id": "g_lang", "name": "LANG", "key": "LANG", "value": "en_US.UTF-8"},
            {"id": "g_only", "name": "GLOBAL_ONLY", "key": "GLOBAL_ONLY", "value": "g"},
        ],
    )
    SettingsManager().set(
        config.USER_CONF_GLOBAL_VARIABLES,
        {"g_lang": True, "g_only": True},
    )

    captured_envs = []
    monkeypatch.setattr(
        "core.launchers.launcher_wine_game.ExecutionManager.run",
        lambda cmd, env, **kw: captured_envs.append(dict(env)) or type("P", (), {"pid": 1})(),
    )
    monkeypatch.setattr(SystemUtils, "get_default_terminal", lambda: "xterm")

    # 1) 游戏启动：只叠加容器与游戏，全局变量已在创建游戏时写入
    game_launcher = LauncherWineGame("G1")
    game_launcher.prefix_info = PrefixManager.get_prefix_info("env-p")
    game_launcher.game = GameCard(
        name="G1",
        path="/games/g.exe",
        prefix="env-p",
        vndb="",
        envvar={"LANG": "zh_CN.UTF-8"},
    )
    game_launcher.prepare_environment()
    assert "GLOBAL_ONLY" not in game_launcher.env
    assert game_launcher.env["PREFIX_ONLY"] == "1"
    assert game_launcher.env["LANG"] == "zh_CN.UTF-8"
    assert game_launcher.env["WINEPREFIX"] == str(pfx)

    # 2) run_in_prefix（同时覆盖 Wine 工具）
    util_launcher = LauncherWineGame("UtilityMode")
    util_launcher.run_in_prefix("winecfg", "env-p")
    assert captured_envs[-1]["GLOBAL_ONLY"] == "g"
    assert captured_envs[-1]["PREFIX_ONLY"] == "1"
    assert captured_envs[-1]["LANG"] == "ja_JP.UTF-8"
    assert captured_envs[-1]["WINEPREFIX"] == str(pfx)

    # 3) open_terminal
    term_launcher = LauncherWineGame("UtilityMode")
    term_launcher.open_terminal("env-p")
    assert captured_envs[-1]["GLOBAL_ONLY"] == "g"
    assert captured_envs[-1]["PREFIX_ONLY"] == "1"
    assert captured_envs[-1]["LANG"] == "ja_JP.UTF-8"
    assert captured_envs[-1]["WINEPREFIX"] == str(pfx)

    # 4) PrefixService.run_tool
    PrefixService.run_tool("env-p", "regedit")
    assert captured_envs[-1]["GLOBAL_ONLY"] == "g"
    assert captured_envs[-1]["PREFIX_ONLY"] == "1"
    assert captured_envs[-1]["LANG"] == "ja_JP.UTF-8"
    assert captured_envs[-1]["WINEPREFIX"] == str(pfx)


def test_prefix_envvar_legacy_load_clone_restore_and_vm(qapp, monkeypatch):
    # 旧配置缺少 envvar 字段时默认 {}
    legacy = Prefix.from_dict("old", {"path": "/tmp/o", "runner": "/r", "type": "wine"})
    assert legacy.envvar == {}

    pfx = config.PREFIXES_DIR / "ev-p"
    (pfx / "drive_c").mkdir(parents=True)
    meta = {
        "name": "ev-p",
        "path": str(pfx),
        "runner": "/r/wine",
        "type": "wine",
        "envvar": {"LANG": "ja_JP.UTF-8", "TZ": "Asia/Tokyo"},
    }
    config.PREFIXES_DATA.write_text(json.dumps({"ev-p": meta}), encoding="utf-8")
    monkeypatch.setattr("core.prefix_backup.is_prefix_running", lambda path: False)

    # 备份与恢复保留 envvar
    b_dir = create_backup("ev-p", pfx, meta)
    restored = {}
    restore_backup("ev-p", pfx, b_dir.name, update_metadata_fn=lambda m: restored.update(m))
    assert restored["envvar"] == {"LANG": "ja_JP.UTF-8", "TZ": "Asia/Tokyo"}

    # 克隆保留 envvar
    cloned = {}
    clone_prefix("ev-p", pfx, "ev-clone", meta, write_metadata_fn=lambda m: cloned.update(m))
    assert cloned["envvar"] == {"LANG": "ja_JP.UTF-8", "TZ": "Asia/Tokyo"}

    # PrefixesViewModel 暴露 envvarText
    vm = PrefixesViewModel(console=ConsoleSession())
    vm.select("ev-p")
    assert "LANG=ja_JP.UTF-8" in vm.selected["envvarText"]
    assert "TZ=Asia/Tokyo" in vm.selected["envvarText"]

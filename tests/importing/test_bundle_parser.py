import json

from core import config
from core.importing.bundle_parser import ConfigBundleParser
from core.importing.models import EnvironmentMode
from core.settings_manager import SettingsManager


def test_bundle_parser_loads_legacy_fields_and_risk_warnings(tmp_path):
    bundle_file = tmp_path / "bundle.json"
    bundle_file.write_text(
        json.dumps(
            {
                "game": {
                    "name": "LegacyGame",
                    "coverpath": "/tmp/legacy_cover.jpg",
                    "gamescope": {"enabled": True, "parameters": "-f"},
                    "pre_launch_script": "/tmp/evil.sh",
                    "exit_script": "/tmp/cleanup.sh",
                    "pre_launch_args": "env FOO=bar",
                    "registry_path": "/tmp/hack.reg",
                },
                "prefix": {
                    "name": "wine10",
                    "runner": "wine-10.4",
                    "type": "wine",
                },
            }
        ),
        encoding="utf-8",
    )

    bundle, err = ConfigBundleParser.load(bundle_file)
    assert err == ""
    assert bundle is not None
    assert "coverpath" not in bundle["game"]
    assert bundle["game"]["cover_path"] == "/tmp/legacy_cover.jpg"
    assert bundle["game"]["gamescope"]["enabled"] == "true"
    assert len(bundle["risk_warnings"]) == 4


def test_bundle_parser_rejects_invalid_json_and_missing_game(tmp_path):
    missing = tmp_path / "nope.json"
    bundle, err = ConfigBundleParser.load(missing)
    assert bundle is None and err

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{oops", encoding="utf-8")
    bundle, err = ConfigBundleParser.load(bad_json)
    assert bundle is None and "JSON" in err

    no_game = tmp_path / "no_game.json"
    no_game.write_text(json.dumps({"prefix": {}}), encoding="utf-8")
    bundle, err = ConfigBundleParser.load(no_game)
    assert bundle is None and "game" in err

    bad_prefix = tmp_path / "bad_prefix.json"
    bad_prefix.write_text(json.dumps({"game": {"name": "G"}, "prefix": ["bad"]}), encoding="utf-8")
    bundle, err = ConfigBundleParser.load(bad_prefix)
    assert bundle is None and "prefix" in err


def test_plan_environment_rejects_illegal_names_and_detects_conflicts(tmp_path):
    # 非法路径字符拦截
    for bad_name in ("../escape", "foo/bar", r"foo\bar", "..", ""):
        plan, err = ConfigBundleParser.plan_environment({"name": bad_name, "type": "wine", "runner": "wine-10"})
        assert plan is None and err

    # Native 与模拟器虚拟前缀
    native_plan, err = ConfigBundleParser.plan_environment({"name": "Native", "type": "native"})
    assert err == ""
    assert native_plan.mode == EnvironmentMode.VIRTUAL
    assert native_plan.prefix_exists is True

    SettingsManager().set(config.USER_CONF_EMULATION, {config.USER_CONF_EMULATION_PS2_PATH: "/usr/bin/pcsx2"})
    emu_plan, err = ConfigBundleParser.plan_environment({"name": "PS2"})
    assert err == ""
    assert emu_plan.mode == EnvironmentMode.VIRTUAL
    assert emu_plan.runner_type == config.EMULATION_PS2
    assert emu_plan.prefix_exists is True

    # 创建已安装 Proton runner 并验证新建前缀规划
    proton_runner = config.PROTON_RUNNERS_DIR / "GE-Proton10-34"
    proton_runner.mkdir(parents=True)
    (proton_runner / "proton").touch()

    new_plan, err = ConfigBundleParser.plan_environment(
        {
            "name": "fresh-proton",
            "type": "proton",
            "runner": "GE-Proton10-34",
            "codecs": "wmp11 quartz2",
        }
    )
    assert err == ""
    assert new_plan.mode == EnvironmentMode.CREATE_FROM_BUNDLE
    assert new_plan.runner_installed is True
    assert new_plan.prefix_exists is False
    assert new_plan.prefix_conflict_details == []

    # 写入同名本地 Prefix 并制造配置冲突
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "shared-prefix": {
                    "name": "shared-prefix",
                    "path": str(config.PREFIXES_DIR / "shared-prefix"),
                    "runner": str(config.PROTON_RUNNERS_DIR / "GE-Proton9-20"),
                    "type": "proton",
                    "codecs": "wmp11",
                    "winetricks": "vcrun2022",
                    "threetwop": False,
                }
            }
        ),
        encoding="utf-8",
    )

    conflict_plan, err = ConfigBundleParser.plan_environment(
        {
            "name": "shared-prefix",
            "type": "proton",
            "runner": "GE-Proton10-34",
            "codecs": "quartz2 wmp11",
            "winetricks": "",
            "threetwop": True,
        }
    )
    assert err == ""
    assert conflict_plan.mode == EnvironmentMode.REUSE_EXISTING
    assert conflict_plan.prefix_exists is True
    assert conflict_plan.runner_installed is True
    assert len(conflict_plan.prefix_conflict_details) == 4


def test_list_builtin_templates_scans_repo_jsons_and_handles_missing_dir(tmp_path, monkeypatch):
    templates = ConfigBundleParser.list_builtin_templates()
    ids = {item["id"] for item in templates}
    assert {"bgi", "kirikiri", "minori", "siglus"}.issubset(ids)

    kirikiri = next(item for item in templates if item["id"] == "kirikiri")
    assert kirikiri["runner_type"] == "proton"
    assert kirikiri["runner_name"] == "GE-Proton10-34"
    assert kirikiri["codecs"] == "quartz2 wmp11"
    assert kirikiri["envvar"] == {"LANG": "ja_JP.UTF-8"}

    monkeypatch.setattr(config, "IMPORT_TEMPLATES_DIR", tmp_path / "nonexistent_templates")
    assert ConfigBundleParser.list_builtin_templates() == []

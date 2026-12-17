import json
from pathlib import Path

from core import config
from core.game_manager import GameManager
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.settings_manager import SettingsManager
from services.game_import_service import GameImportService


class _RecordingQueue:
    def __init__(self):
        self.tasks = []

    def add_task(self, cmd, env, description, on_finished_callback=None):
        self.tasks.append(
            {
                "cmd": cmd,
                "env": env,
                "description": description,
                "callback": on_finished_callback,
            }
        )


def test_game_import_service_load_and_validate(tmp_path):
    bad_file = tmp_path / "broken.json"
    bad_file.write_text("{invalid json", encoding="utf-8")
    assert GameImportService.load(bad_file) is None

    good_file = tmp_path / "good.json"
    good_file.write_text(
        json.dumps({"game": {"name": "Summer"}, "prefix": {"name": "pfx", "type": "wine"}}),
        encoding="utf-8",
    )
    loaded = GameImportService.load(good_file)
    assert loaded == {"game": {"name": "Summer"}, "prefix": {"name": "pfx", "type": "wine"}}

    assert GameImportService.validate("   ", "/a.exe") == "Name is required"
    assert GameImportService.validate("Summer", "   ") == "Executable path is required"

    GameManager.add_game("/games/s.exe", "Summer", config.NATIVE_PREFIX_NAME, "")
    assert (
        GameImportService.validate("Summer", "/games/s2.exe")
        == "A game named 'Summer' already exists in the library."
    )
    assert GameImportService.validate("Summer2", "/games/s2.exe") == ""


def test_game_import_service_register_env_vars_and_unknown_runner():
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [{"id": "existing", "name": "Existing", "key": "EXIST", "value": "1"}],
    )
    GameImportService.register_env_vars(
        {"envvar": {"EXIST": "override", "WINEESYNC": "1", "MY VAR": "abc"}},
        {"type": "wine"},
    )
    vars_list = SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, [])
    assert [v["key"] for v in vars_list] == ["EXIST", "WINEESYNC", "MY VAR"]
    assert vars_list[0]["value"] == "1"
    assert vars_list[1] == {"id": "wineesync", "name": "WINEESYNC", "key": "WINEESYNC", "value": "1", "req": "wine"}
    assert vars_list[2]["id"] == "my_var"

    queue = _RecordingQueue()
    err = GameImportService.build_tasks(
        queue,
        {"name": "GameX", "path": "/g.exe"},
        {"name": "pfx", "type": "dosbox", "runner": "x"},
    )
    assert err == "Unknown runner type 'dosbox' in import file."
    assert queue.tasks == []


def test_game_import_service_build_tasks_order_and_descriptions(tmp_path, monkeypatch):
    # runner 不存在且 prefix 不存在：下载、解压、prefix 初始化、字体/DPI/Wayland/DXVK、封面、注册
    monkeypatch.setattr(RunnerManagerInterface, "is_runner_valid", staticmethod(lambda _p: False))
    SettingsManager().set(config.USER_CONF_FONT_FOLDER, "")

    def _fake_create_prefix(self, runner_path, codecs="", winetricks="", threetwop=False, executor=None):
        executor.add_task(["echo", "create"], {}, "Creating wine prefix")
        return True

    def _fake_dpi(self, executor=None):
        executor.add_task(["echo", "dpi"], {}, "Setting prefix DPI")

    def _fake_wayland(self, executor=None):
        executor.add_task(["echo", "wayland"], {}, "Enabling Wayland driver")

    def _fake_dxvk(self, executor=None):
        executor.add_task(lambda logger: None, {}, "Downloading and Installing DXVK")

    monkeypatch.setattr(PrefixManager, "create_prefix", _fake_create_prefix)
    monkeypatch.setattr(PrefixManager, "set_prefix_dpi", _fake_dpi)
    monkeypatch.setattr(PrefixManager, "enable_wayland_driver", _fake_wayland)
    monkeypatch.setattr(PrefixManager, "install_dxvk", _fake_dxvk)

    q1 = _RecordingQueue()
    err = GameImportService.build_tasks(
        q1,
        {"name": "CLANNAD", "path": "/games/c.exe", "vndb": "v4"},
        {
            "name": "pfx-wine",
            "type": "wine",
            "runner": "wine-10-amd64",
            "fonts": True,
            "dpi": True,
            "wayland": True,
        },
    )
    assert err == ""
    assert [t["description"] for t in q1.tasks] == [
        "Downloading runner: wine-10-amd64",
        "Extracting runner: wine-10-amd64",
        "Creating wine prefix",
        "Fonts",
        "Setting prefix DPI",
        "Enabling Wayland driver",
        "Downloading and Installing DXVK",
        "Downloading game artwork",
        "Registering game: CLANNAD",
    ]

    # runner 与 prefix 都已存在：检查 runner、检查 prefix、封面、注册
    monkeypatch.setattr(RunnerManagerInterface, "is_runner_valid", staticmethod(lambda _p: True))
    monkeypatch.setattr(
        PrefixManager,
        "get_prefix_info",
        staticmethod(lambda name: {"name": name, "type": "proton"}),
    )
    q2 = _RecordingQueue()
    err2 = GameImportService.build_tasks(
        q2,
        {"name": "SP", "path": "/games/sp.exe"},
        {"name": "pfx-proton", "type": "proton", "runner": "GE-Proton"},
    )
    assert err2 == ""
    assert [t["description"] for t in q2.tasks] == [
        "Checking runner",
        "Checking prefix",
        "Downloading game artwork",
        "Registering game: SP",
    ]

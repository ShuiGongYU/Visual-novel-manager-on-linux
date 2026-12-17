import datetime as dt
import json
import time

from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from core.model.game_card import GameCard, Pc98Settings
from core.platform_profile import Feature, PlatformProfile
from core.regedit_management import RegeditManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.console_vm import ConsoleSession
from viewmodels.game_editor_vm import GameEditorViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _setup_prefixes():
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "wine-a": {"name": "wine-a", "type": "wine", "path": "/tmp/pa", "runner": "/tmp/rw"},
                "wine-b": {"name": "wine-b", "type": "wine", "path": "/tmp/pb", "runner": "/tmp/rw"},
                "proton-a": {"name": "proton-a", "type": "proton", "path": "/tmp/pp", "runner": "/tmp/rp"},
                config.EMULATION_PC98: {
                    "name": config.EMULATION_PC98,
                    "type": config.EMULATION_PC98,
                    "path": "/tmp/pc98",
                    "runner": "/tmp/npc",
                },
            }
        ),
        encoding="utf-8",
    )


def _make_vm(monkeypatch, platform):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)
    console = ConsoleSession()
    vm = GameEditorViewModel(
        platform=platform,
        console=console,
        session_service=GameSessionService.get_instance(),
        process_manager=GameProcessManager.get_instance(),
    )
    vm._autosave_timer.setInterval(30)
    return vm, console


def test_advanced_settings_json_parity_proton_wine_pc98_and_capabilities(qapp, monkeypatch):
    fixed_now = dt.datetime(2026, 12, 17, 11, 0, 0)

    class _FixedDateTime(dt.datetime):
        @classmethod
        def today(cls):
            return fixed_now

    monkeypatch.setattr("core.game_manager.datetime", _FixedDateTime)
    _setup_prefixes()
    monkeypatch.setattr(SystemUtils, "get_runtime_type", staticmethod(lambda: "flatpak"))
    SettingsManager().set(config.USER_CONF_TIMETRACKER, {"timetracking": True})

    def _raw(name: str) -> dict:
        return json.loads(config.GAMES_DATA.read_text(encoding="utf-8"))[name]

    # Proton + 完整平台能力 + 计时开启 + autostart override
    GameManager.add_game("/games/p.exe", "ProtonGame", "proton-a", "")
    full_plat = PlatformProfile("full", frozenset(Feature))
    vm, _ = _make_vm(monkeypatch, full_plat)
    vm.load("ProtonGame")
    assert vm.advanced.isProton is True
    assert vm.advanced.registryVisible is True
    assert vm.advanced.networkVisible is True
    assert vm.advanced.timetrackingEnabled is True

    vm.advanced.set_umu_store("steam")
    vm.advanced.set_umu_game_id("umu-123")
    vm.advanced.set_pre_launch_args("MANGOHUD=1")
    vm.advanced.set_arguments("-windowed")
    vm.advanced.set_pre_launch_script("/scripts/pre.sh")
    vm.advanced.set_pre_launch_script_wait(True)
    vm.advanced.set_exit_script("/scripts/post.sh")
    vm.advanced.set_autostart_use_global(False)
    vm.advanced.set_autostart(True)
    vm.advanced.set_registry_path("  HKCU\\Software\\Key  ")
    vm.advanced.set_disable_network(True)
    vm.flush()

    expected_proton = GameCard(
        name="ProtonGame",
        path="/games/p.exe",
        prefix="proton-a",
        vndb="",
        umu_store="steam",
        umu_gameid="umu-123",
        pre_launch_args="MANGOHUD=1",
        arguments="-windowed",
        pre_launch_script="/scripts/pre.sh",
        pre_launch_script_wait=True,
        exit_script="/scripts/post.sh",
        timetracker_autostart=True,
        registry_path="HKCU\\Software\\Key",
        disable_network=True,
        update_date=fixed_now.strftime("%Y-%m-%d %H:%M:%S"),
    ).to_dict()
    assert _raw("ProtonGame") == expected_proton

    # 切回 use global autostart -> None
    vm.advanced.set_autostart_use_global(True)
    vm.flush()
    expected_proton["timetracker_autostart"] = None
    assert _raw("ProtonGame") == expected_proton

    # Wine + 受限平台（无网络隔离与注册表管理）+ 计时关闭 -> 不改写旧有字段
    SettingsManager().set(config.USER_CONF_TIMETRACKER, {"timetracking": False})
    GameManager.add_game("/games/w.exe", "WineGame", "wine-a", "")
    GameManager.update_game(
        "WineGame",
        {"disable_network": False, "registry_path": "HKLM\\Kept", "timetracker_autostart": False},
    )
    limited_plat = PlatformProfile(
        "limited",
        frozenset({Feature.EMULATION, Feature.PREFIXES, Feature.ADVANCED_SETTINGS}),
    )
    vm_lim, _ = _make_vm(monkeypatch, limited_plat)
    vm_lim.load("WineGame")
    assert vm_lim.advanced.isProton is False
    assert vm_lim.advanced.registryVisible is False
    assert vm_lim.advanced.networkVisible is False
    assert vm_lim.advanced.timetrackingEnabled is False
    vm_lim.advanced.set_arguments("--lang=jp")
    vm_lim.advanced.textEdited()
    vm_lim.advanced.editingFinished()
    vm_lim.flush()
    assert _raw("WineGame")["registry_path"] == "HKLM\\Kept"
    assert _raw("WineGame")["timetracker_autostart"] is False
    assert _raw("WineGame")["arguments"] == "--lang=jp"

    # PC-98 覆盖参数逐项写回与清空回 Core default
    GameManager.add_game("/games/pc98.hdi", "PC98Game", config.EMULATION_PC98, "")
    vm.load("PC98Game")
    assert vm.advanced.isPc98 is True
    vm.advanced.setPc98Field("model", "PC-9801VX")
    vm.advanced.setPc98Field("base_clock", "2.4576 MHz")
    vm.advanced.setPc98Field("cpu_multiplier", "16")
    vm.advanced.setPc98Field("ram_size", "16")
    vm.advanced.setPc98Field("sound_board", "PC9801-86")
    vm.advanced.setPc98Field("gdc", "uPD72020")
    vm.flush()

    expected_pc98 = GameCard(
        name="PC98Game",
        path="/games/pc98.hdi",
        prefix=config.EMULATION_PC98,
        vndb="",
        pc98=Pc98Settings(
            model="PC-9801VX",
            base_clock="2.4576 MHz",
            cpu_multiplier="16",
            ram_size="16",
            sound_board="PC9801-86",
            gdc="uPD72020",
        ),
        update_date=fixed_now.strftime("%Y-%m-%d %H:%M:%S"),
    ).to_dict()
    assert _raw("PC98Game") == expected_pc98


def test_advanced_settings_registry_detect_and_copy(qapp, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/r.exe", "RegGame", "wine-a", "")
    vm, console = _make_vm(monkeypatch, PlatformProfile("full", frozenset(Feature)))
    vm.load("RegGame")

    errors = []
    infos = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))
    vm.infoRequested.connect(lambda t, m: infos.append((t, m)))

    # detect 抛错
    def _boom(_game):
        raise ValueError("missing prefix dir")

    monkeypatch.setattr(RegeditManager, "find_registry_keys", staticmethod(_boom))
    vm.advanced.detectRegistry()
    assert errors == [("Registry Detection Failed", "missing prefix dir")]

    # detect 无结果
    monkeypatch.setattr(RegeditManager, "find_registry_keys", staticmethod(lambda _g: []))
    vm.advanced.detectRegistry()
    assert infos[-1][0] == "Registry Key Not Found"

    # detect 多结果填第一个，其余前 5 个放 alternatives
    monkeypatch.setattr(
        RegeditManager,
        "find_registry_keys",
        staticmethod(lambda _g: [f"HKCU\\K{i}" for i in range(8)]),
    )
    vm.advanced.detectRegistry()
    assert vm.advanced.registryPath == "HKCU\\K0"
    assert vm.advanced.registryAlternatives == [f"HKCU\\K{i}" for i in range(1, 6)]

    # copyRegistry 路径空 -> info，正常 -> 入队并清理
    vm.advanced.set_registry_path("")
    vm.advanced.copyRegistry("wine-b")
    assert infos[-1][0] == "Registry Path Required"

    cleaned = []
    monkeypatch.setattr(
        RegeditManager,
        "queue_registry_copy",
        classmethod(
            lambda cls, path, src, tgt, executor, game=None: (
                executor.add_task(lambda logger: logger("copied"), {}, "Copy"),
                lambda: cleaned.append(True),
            )[1]
        ),
    )
    vm.advanced.set_registry_path("HKCU\\K0")
    vm.advanced.copyRegistry("wine-b")
    assert _wait_until(lambda: cleaned == [True] and console.succeeded is True)


def test_main_form_autosave_leaves_untouched_advanced_fields(qapp, monkeypatch):
    _setup_prefixes()
    # 网络隔离不可用时，旧值只在用户改高级设置时才会被改写
    monkeypatch.setattr(SystemUtils, "get_runtime_type", staticmethod(lambda: "native"))
    monkeypatch.setattr(SystemUtils, "get_firejail_path", staticmethod(lambda: None))
    GameManager.add_game("/games/w.exe", "WineGame", "wine-a", "")
    GameManager.update_game("WineGame", {"disable_network": True, "registry_path": " HKLM\\Soft "})

    vm, _ = _make_vm(monkeypatch, PlatformProfile("full", frozenset(Feature)))
    vm.load("WineGame")
    vm.set_path("/games/w2.exe")
    vm.textEdited()
    vm.flush()

    card = GameManager.get_game("WineGame")
    assert card.path == "/games/w2.exe"
    assert card.disable_network is True
    assert card.registry_path == " HKLM\\Soft "

    vm.advanced.set_arguments("-windowed")
    vm.advanced.textEdited()
    vm.flush()
    card = GameManager.get_game("WineGame")
    assert card.arguments == "-windowed"
    assert card.disable_network is False
    assert card.registry_path == "HKLM\\Soft"

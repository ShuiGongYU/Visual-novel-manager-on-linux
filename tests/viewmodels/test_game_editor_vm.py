import datetime as dt
import json
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from core.model.game_card import GameCard, GameScope, RtUpscaler
from core.platform_profile import Feature, PlatformProfile
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_events import GameEvents


def _wait_until(predicate, timeout_ms: int = 1500) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


class _FakeMetadataService(QObject):
    metadata_updated = Signal(str)

    def __init__(self, *, sgdb_ok: bool = True):
        super().__init__()
        self.sgdb_ok = sgdb_ok
        self.vndb_calls: list[tuple[str, str, str]] = []
        self.sgdb_calls: list[tuple[str, int]] = []
        self.discard_calls: list[tuple[str, set[str]]] = []

    def discard_source_detail(self, name: str, sources) -> None:
        self.discard_calls.append((name, set(sources)))

    def fetch_vndb(self, name: str, vndb_id: str, current_cover_path: str = "") -> None:
        self.vndb_calls.append((name, vndb_id, current_cover_path))

    def fetch_sgdb_cover(self, name: str, sgdb_id: int) -> bool:
        self.sgdb_calls.append((name, sgdb_id))
        return self.sgdb_ok


def _setup_prefixes():
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "wine-default": {
                    "name": "wine-default",
                    "type": "wine",
                    "path": "/tmp/pfx-wine",
                    "runner": "/tmp/wine",
                },
                "proton-ge": {
                    "name": "proton-ge",
                    "type": "proton",
                    "path": "/tmp/pfx-proton",
                    "runner": "/tmp/proton",
                },
            }
        ),
        encoding="utf-8",
    )


def _make_vm(monkeypatch, *, events=None, meta=None, platform=None):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)
    meta_svc = meta or _FakeMetadataService()
    vm = GameEditorViewModel(
        events=events,
        platform=platform or PlatformProfile("test", frozenset(Feature)),
        metadata_service=meta_svc,
        session_service=GameSessionService.get_instance(),
        process_manager=GameProcessManager.get_instance(),
    )
    vm._autosave_timer.setInterval(40)
    return vm, meta_svc


def test_autosave_debounce_active_gating_and_flush_points(qapp, tmp_path, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/clannad.exe", "CLANNAD", "wine-default", "v4")
    GameManager.add_game("/games/sp.exe", "Summer Pockets", "proton-ge", "v20424")
    vm, _ = _make_vm(monkeypatch)

    vm.load("CLANNAD")
    assert vm.mode == "edit"

    # textEdited 阻止定时器运行；直到 editingFinished 才启动 600ms 防抖
    vm.set_path("/games/clannad_hd.exe")
    vm.textEdited()
    QTest.qWait(90)
    assert GameManager.get_game("CLANNAD").path == "/games/clannad.exe"

    vm.editingFinished()
    assert _wait_until(lambda: GameManager.get_game("CLANNAD").path == "/games/clannad_hd.exe")

    # flush 调用点：load / startCreate / close / exportTo / toggleRun / open* / deleteGame
    vm.set_path("/games/clannad_flush_load.exe")
    vm.textEdited()
    vm.load("Summer Pockets")
    assert GameManager.get_game("CLANNAD").path == "/games/clannad_flush_load.exe"

    vm.set_path("/games/sp_close.exe")
    vm.textEdited()
    vm.close()
    assert vm.mode == ""
    assert GameManager.get_game("Summer Pockets").path == "/games/sp_close.exe"

    vm.load("Summer Pockets")
    vm.set_path("/games/sp_export.exe")
    vm.textEdited()
    out_file = tmp_path / "exported"
    vm.exportTo(out_file.as_uri())
    assert GameManager.get_game("Summer Pockets").path == "/games/sp_export.exe"
    assert (tmp_path / "exported.json").exists()

    vm.set_path("/games/sp_adv.exe")
    vm.textEdited()
    vm.openAdvanced()
    assert GameManager.get_game("Summer Pockets").path == "/games/sp_adv.exe"


def test_create_mode_gating_defaults_duplicate_guard_and_prefix_switch(
    qapp, tmp_path, monkeypatch
):
    _setup_prefixes()
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", True)
    SettingsManager().set(
        config.USER_CONF_SAVEDATA,
        {
            config.USER_CONF_SAVEDATA_ENABLED: True,
            config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES: True,
        },
    )
    SettingsManager().set(config.USER_CONF_GAMESCOPE_ENABLED, True)
    SettingsManager().set(config.USER_CONF_GAMESCOPE_PARAMS, "-w 1920 -h 1080")
    SettingsManager().set(config.USER_CONF_RT_UPSCALER_ENABLED, True)
    SettingsManager().set(config.USER_CONF_RT_UPSCALER_PARAMS, "--profile 1080p")
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [
            {"id": "w1", "name": "Wine Only", "key": "WINEDBG", "value": "-all", "req": "wine"},
            {"id": "p1", "name": "Proton Only", "key": "PROTON_LOG", "value": "1", "req": "proton"},
            {"id": "b1", "name": "Both", "key": "LANG", "value": "ja_JP.UTF-8", "req": ""},
        ],
    )
    SettingsManager().set(config.USER_CONF_GLOBAL_VARIABLES, {"w1": True, "p1": True, "b1": True})

    GameManager.add_game("/games/existing.exe", "Existing", "wine-default", "v1")
    vm, _ = _make_vm(monkeypatch)
    created_names = []
    vm.createFinished.connect(created_names.append)

    vm.startCreate()
    assert vm.mode == "create"
    assert vm.gdrive is True
    assert vm.gamescopeEnabled is True
    assert vm.gamescopeParams == "-w 1920 -h 1080"
    # 双开默认规整为 Gamescope，但保留 upscaler 参数
    assert vm.upscalerEnabled is False
    assert vm.upscalerParams == "--profile 1080p"
    assert vm.prefix == ""
    assert [v["id"] for v in vm.envVars] == ["w1", "b1"]

    # 新建模式缺 path/prefix 时静默跳过保存
    vm.set_name("Existing")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()
    assert vm.mode == "create"

    # 重名防护：补全 path 与 prefix 后不覆盖已有记录且给出行内提示
    vm.set_path("/games/new.exe")
    vm.setPrefix("proton-ge")
    vm.flush()
    assert [v["id"] for v in vm.envVars if v["checked"]] == ["p1", "b1"]
    assert vm.statusText == "A game named 'Existing' already exists."
    assert GameManager.get_game("Existing").path == "/games/existing.exe"
    assert vm.mode == "create"

    # 改用不重名并切换回 wine prefix：使用新建模式默认值保存并转为 edit 模式
    vm.set_name("New VN")
    vm.setPrefix("wine-default")
    vm.textEdited()
    vm.editingFinished()
    assert _wait_until(lambda: vm.mode == "edit")
    assert created_names == ["New VN"]
    assert vm.statusText == ""
    saved_card = GameManager.get_game("New VN")
    assert saved_card is not None
    assert saved_card.envvar == {"WINEDBG": "-all", "LANG": "ja_JP.UTF-8"}

    # 编辑模式切换 prefix：保留当前界面已勾选变量，并在存档位于 prefix 内且启用 gdrive 时告警
    save_inside = tmp_path / "pfx-wine" / "saves"
    save_inside.mkdir(parents=True)
    monkeypatch.setattr(
        SavedataManager,
        "is_savedata_inside_prefix",
        staticmethod(lambda _gd: True),
    )
    warnings = []
    vm.prefixChangeWarning.connect(lambda t, m: warnings.append((t, m)))
    vm.setEnvVar("w1", False)
    vm.setPrefix("proton-ge")
    assert len(warnings) == 1
    assert [v["id"] for v in vm.envVars if v["checked"]] == ["b1"]


def test_metadata_fetch_branches_and_api_key_error(qapp, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/m.exe", "MetaGame", "wine-default", "")

    vm, meta = _make_vm(monkeypatch, meta=_FakeMetadataService(sgdb_ok=False))
    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))
    vm.load("MetaGame")

    # 非法 sgdb ID 仅记日志不调用服务
    vm.set_metadata_id("sgdb_bad")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()
    assert meta.vndb_calls == []
    assert meta.sgdb_calls == []

    # 合法 sgdb ID 且返回 False -> 发 errorOccurred
    vm.set_metadata_id("sgdb12345")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()
    assert meta.sgdb_calls == [("MetaGame", 12345)]
    assert errors and errors[0][0] == "No API Key"

    # 合法 VNDB ID 且变更 -> 触发 fetch_vndb；同名再编辑其他字段时因 metadataId 未变不重复拉取
    vm.set_metadata_id("v11")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()
    assert meta.vndb_calls == [("MetaGame", "v11", "")]
    assert [lnk["title"] for lnk in vm.links] == ["VNDB", "ErogameScape", "EGS_V2"]

    vm.set_path("/games/m2.exe")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()
    assert len(meta.vndb_calls) == 1


def test_create_mode_defaults_skip_variables_set_by_prefix(qapp, monkeypatch):
    _setup_prefixes()
    prefixes = json.loads(config.PREFIXES_DATA.read_text(encoding="utf-8"))
    prefixes["wine-default"]["envvar"] = {"LANG": "zh_CN.UTF-8"}
    config.PREFIXES_DATA.write_text(json.dumps(prefixes), encoding="utf-8")
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [
            {"id": "lang", "name": "Japanese", "key": "LANG", "value": "ja_JP.UTF-8", "req": ""},
            {"id": "tz", "name": "Tokyo", "key": "TZ", "value": "Asia/Tokyo", "req": ""},
        ],
    )
    SettingsManager().set(config.USER_CONF_GLOBAL_VARIABLES, {"lang": True, "tz": True})

    vm, _ = _make_vm(monkeypatch)
    vm.startCreate()
    vm.set_name("Layered")
    vm.set_path("/games/layered.exe")
    vm.setPrefix("wine-default")
    assert [v["id"] for v in vm.envVars if v["checked"]] == ["tz"]

    # 改选未设置该变量的容器后恢复全局默认
    vm.setPrefix("proton-ge")
    assert [v["id"] for v in vm.envVars if v["checked"]] == ["lang", "tz"]

    vm.setPrefix("wine-default")
    vm.flush()
    assert GameManager.get_game("Layered").envvar == {"TZ": "Asia/Tokyo"}


def test_json_parity_with_legacy_save_data(qapp, tmp_path, monkeypatch):
    """验证检查器在编辑、新建、改名、清封面四种场景写出的 JSON 与旧 save_data 逐键一致。"""
    fixed_now = dt.datetime(2026, 12, 17, 10, 0, 0)

    class _FixedDateTime(dt.datetime):
        @classmethod
        def today(cls):
            return fixed_now

    monkeypatch.setattr("core.game_manager.datetime", _FixedDateTime)
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", False)
    _setup_prefixes()
    SettingsManager().set(
        config.USER_CONF_ENV_VARIABLE_LIST,
        [
            {"id": "lang", "name": "Japanese", "key": "LANG", "value": "ja_JP.UTF-8", "req": ""},
            {"id": "fsync", "name": "FSYNC", "key": "WINEFSYNC", "value": "1", "req": "wine"},
        ],
    )
    SettingsManager().set(config.USER_CONF_GLOBAL_VARIABLES, {})

    def _raw_record(name: str) -> dict:
        return json.loads(config.GAMES_DATA.read_text(encoding="utf-8"))[name]

    vm, _ = _make_vm(monkeypatch)

    # 场景 1：新建
    vm.startCreate()
    vm.set_name("CreatedGame")
    vm.set_path("/games/created.exe")
    vm.setPrefix("wine-default")
    vm.set_metadata_id("v99")
    vm.gdrive = True
    vm.gamescopeEnabled = True
    vm.set_gamescope_params("-W 1920")
    vm.setEnvVar("lang", True)
    vm.flush()

    expected_create = GameCard(
        name="CreatedGame",
        path="/games/created.exe",
        prefix="wine-default",
        vndb="v99",
        manual_name=True,
        gdrive=True,
        envvar={"LANG": "ja_JP.UTF-8"},
        gamescope=GameScope(enabled="true", parameters="-W 1920"),
        rtUpscaler=RtUpscaler(enabled="false", parameters=""),
        update_date=fixed_now.strftime("%Y-%m-%d %H:%M:%S"),
    ).to_dict()
    assert _raw_record("CreatedGame") == expected_create

    # 场景 2：编辑并保留外部修改的 status / tags / developers / last_played
    GameManager.update_game(
        "CreatedGame",
        {
            "status": "completed",
            "tags": ["Playing"],
            "developers": ["Key"],
            "last_played": "2026-12-16 12:00:00",
        },
    )
    vm.set_path("/games/created_v2.exe")
    vm.setEnvVar("fsync", True)
    vm.flush()

    expected_edit = GameCard(
        name="CreatedGame",
        path="/games/created_v2.exe",
        prefix="wine-default",
        vndb="v99",
        manual_name=True,
        gdrive=True,
        status="completed",
        tags=["Playing"],
        developers=["Key"],
        last_played="2026-12-16 12:00:00",
        envvar={"LANG": "ja_JP.UTF-8", "WINEFSYNC": "1"},
        gamescope=GameScope(enabled="true", parameters="-W 1920"),
        rtUpscaler=RtUpscaler(enabled="false", parameters=""),
        update_date=fixed_now.strftime("%Y-%m-%d %H:%M:%S"),
    ).to_dict()
    assert _raw_record("CreatedGame") == expected_edit

    # 场景 3：改名
    vm.set_name("RenamedGame")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()

    expected_rename = dict(expected_edit)
    expected_rename["name"] = "RenamedGame"
    raw_all = json.loads(config.GAMES_DATA.read_text(encoding="utf-8"))
    assert "CreatedGame" not in raw_all
    assert raw_all["RenamedGame"] == expected_rename

    # 场景 4：修改 metadataId 时清空 cover_path / cover_source_url
    cover_file = tmp_path / "cover.png"
    cover_file.write_bytes(b"img")
    GameManager.update_game(
        "RenamedGame",
        {"cover_path": str(cover_file), "cover_source_url": "https://cdn.example/c.png"},
    )
    vm.load("RenamedGame")
    vm.set_metadata_id("sgdb42")
    vm.textEdited()
    vm.editingFinished()
    vm.flush()

    expected_clear = dict(expected_rename)
    expected_clear["vndb"] = "sgdb42"
    expected_clear["cover_path"] = ""
    expected_clear["cover_source_url"] = ""
    assert _raw_record("RenamedGame") == expected_clear


def test_external_events_edit_not_overwritten_by_autosave(qapp, tmp_path, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/clannad.exe", "CLANNAD", "wine-default", "v4")
    events = GameEvents()
    vm, _ = _make_vm(monkeypatch, events=events)
    vm.load("CLANNAD")

    # 检查器打开期间，外部操作改了表单外字段
    GameManager.update_game("CLANNAD", {"cover_path": "/covers/new.jpg", "arguments": "-x"})
    events.gamesChanged.emit()

    vm.set_path("/games/clannad_hd.exe")
    vm.textEdited()
    vm.flush()

    card = GameManager.get_game("CLANNAD")
    assert card.path == "/games/clannad_hd.exe"
    assert card.cover_path == "/covers/new.jpg"
    assert card.arguments == "-x"


def test_open_savedata_management_flushes_and_emits_request(qapp, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/clannad.exe", "CLANNAD", "wine-default", "v4")
    vm, _ = _make_vm(monkeypatch)

    requested = []
    vm.savedataManagementRequested.connect(lambda: requested.append(True))

    # 未加载游戏时不发请求
    vm.openSavedataManagement()
    assert requested == []

    vm.load("CLANNAD")
    vm.openSavedataManagement()
    assert requested == [True]


def test_reload_card_snapshot_syncs_gdrive_flag_after_external_change(qapp, monkeypatch):
    _setup_prefixes()
    GameManager.add_game("/games/clannad.exe", "CLANNAD", "wine-default", "v4")
    vm, _ = _make_vm(monkeypatch)
    vm.load("CLANNAD")
    assert vm.gdrive is False

    GameManager.update_game("CLANNAD", {"gdrive": True})
    vm._reload_card_snapshot()
    assert vm.gdrive is True


def test_folder_url_for_path(qapp, monkeypatch, tmp_path):
    vm, _ = _make_vm(monkeypatch)
    folder = tmp_path / "D.C.II ～100% #1～"
    folder.mkdir()

    assert vm.folderUrlFor(str(folder / "game.exe")).toLocalFile() == str(folder)
    # 目录失效时退回最近的有效上级
    assert vm.folderUrlFor(str(folder / "missing" / "sub" / "game.exe")).toLocalFile() == str(folder)
    # 脚本字段可带参数
    assert vm.folderUrlFor(f"{folder}/run.sh --log /x/y").toLocalFile() == str(folder)

    for invalid in ("", "game.exe"):
        assert vm.folderUrlFor(invalid).isEmpty()


def test_display_tool_mutual_exclusion_and_load_no_autosave(qapp, monkeypatch):
    _setup_prefixes()
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    monkeypatch.setattr(config, "RT_UPSCALING_INSTALLED", True)
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", staticmethod(lambda: (1920, 1080)))

    GameManager.add_game("/games/dual.exe", "Dual", "wine-default", "v1")
    GameManager.update_game(
        "Dual",
        {
            "gamescope": {"enabled": "true", "parameters": "-W 1280 -H 720 -f -F fsr"},
            "rtUpscaler": {"enabled": "true", "parameters": "-m 4x16 -U fsr"},
        },
    )

    vm, _ = _make_vm(monkeypatch)
    saved_events = []
    vm.saved.connect(lambda old, new: saved_events.append((old, new)))

    # 加载旧双开数据规整为 Gamescope，且不触发自动保存
    vm.load("Dual")
    assert vm.gamescopeEnabled is True
    assert vm.upscalerEnabled is False
    assert vm.gamescopeParams == "-W 1280 -H 720 -f -F fsr"
    assert vm.upscalerParams == "-m 4x16 -U fsr"
    vm.flush()
    assert saved_events == []

    # 切到 upscaler：关闭 Gamescope，保留 Gamescope 参数，不覆盖已有 upscaler 参数
    vm.setDisplayTool("upscaler")
    assert vm.gamescopeEnabled is False
    assert vm.upscalerEnabled is True
    assert vm.gamescopeParams == "-W 1280 -H 720 -f -F fsr"
    assert vm.upscalerParams == "-m 4x16 -U fsr"

    # Gamescope 未安装时加载旧双开数据回退到 upscaler
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", False)
    vm.load("Dual")
    assert vm.gamescopeEnabled is False
    assert vm.upscalerEnabled is True
    # 选中未安装的 Gamescope 不写入启用状态
    vm.setDisplayTool("gamescope")
    assert vm.gamescopeEnabled is False
    assert vm.upscalerEnabled is True

    # 首次启用且参数为空时套用全屏清晰
    monkeypatch.setattr(config, "GAMESCOPE_INSTALLED", True)
    vm.set_gamescope_params("")
    vm.setDisplayTool("gamescope")
    assert vm.gamescopeEnabled is True
    assert vm.gamescopeParams == "-W 1920 -H 1080 -f -F fsr"

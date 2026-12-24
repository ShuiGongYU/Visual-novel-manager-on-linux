import json
import time

from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from core.platform_profile import Feature, PlatformProfile
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from services.prefix_service import PrefixService
from viewmodels.console_vm import ConsoleSession
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_events import GameEvents
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _setup_runners_and_prefixes(tmp_path):
    wine_a = config.WINE_RUNNERS_DIR / "wine-10.0-amd64"
    (wine_a / "bin").mkdir(parents=True)
    (wine_a / "bin" / "wine").touch()

    wine_w = config.WINE_RUNNERS_DIR / "wine-10.0-wow64"
    (wine_w / "bin").mkdir(parents=True)
    (wine_w / "bin" / "wine").touch()

    proton_a = config.PROTON_RUNNERS_DIR / "GE-Proton9-20"
    proton_a.mkdir(parents=True)
    (proton_a / "proton").touch()

    p_alpha = config.PREFIXES_DIR / "alpha"
    p_alpha.mkdir(parents=True)
    p_zeta = config.PREFIXES_DIR / "zeta"
    p_zeta.mkdir(parents=True)

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "alpha": {
                    "name": "alpha",
                    "path": str(p_alpha),
                    "runner": str(wine_a),
                    "type": "wine",
                    "codecs": "lavfilters",
                    "winetricks": "quartz custom_verb",
                    "fonts": True,
                    "dpi": True,
                    "wayland": False,
                    "threetwop": True,
                    "update_date": "2026-12-01 10:00:00",
                },
                "zeta": {
                    "name": "zeta",
                    "path": str(p_zeta),
                    "runner": str(proton_a),
                    "type": "proton",
                    "codecs": "",
                    "winetricks": "",
                    "fonts": False,
                    "dpi": False,
                    "wayland": False,
                    "threetwop": False,
                    "update_date": "2026-12-10 12:00:00",
                },
            }
        ),
        encoding="utf-8",
    )
    GameManager.add_game("/g/1.exe", "Clannad", "alpha", "v4")
    GameManager.add_game("/g/2.exe", "Air", "alpha", "v3")
    return wine_a, wine_w, proton_a


def test_prefixes_vm_sort_search_used_by_and_delete_callbacks(qapp, tmp_path):
    _setup_runners_and_prefixes(tmp_path)
    events = []
    game_events = GameEvents()

    vm = PrefixesViewModel(
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("games_changed"),
    )
    game_events.gamesChanged.connect(vm.refresh)

    # 默认按更新时间倒序：zeta (12-10) 在前
    assert vm.count == 2
    assert vm.data(vm.index(0, 0), PrefixesViewModel.NameRole) == "zeta"
    assert vm.data(vm.index(1, 0), PrefixesViewModel.DisplayNameRole) == "alpha (Clannad, Air)"
    assert vm.data(vm.index(1, 0), PrefixesViewModel.UsedByRole) == ["Clannad", "Air"]

    # 按名称排序 A-Z
    vm.set_sort_key("name")
    assert vm.data(vm.index(0, 0), PrefixesViewModel.NameRole) == "alpha"

    # 按使用游戏名过滤会同步命中 displayName，选中被过滤出时自动取消
    vm.select("zeta")
    assert vm.selectedName == "zeta"
    vm.set_search_text("clannad")
    assert vm.filteredCount == 1
    assert vm.selectedName == ""

    vm.set_search_text("")
    vm.select("zeta")
    assert vm.selected["type"] == "proton"

    # 删除选中项按顺序触发 before_mutation -> 删除 -> games_changed
    vm.deleteSelected()
    assert events == ["before", "games_changed"]
    assert vm.count == 1
    assert PrefixManager.get_prefix_info("zeta") is None

    # 监听 gamesChanged 后重算 usedBy
    GameManager.add_game("/g/3.exe", "Kanon", "alpha", "v1")
    game_events.gamesChanged.emit()
    assert vm.data(vm.index(0, 0), PrefixesViewModel.UsedByRole) == ["Clannad", "Air", "Kanon"]


def test_prefix_editor_model_create_edit_parity_and_flows(qapp, tmp_path, monkeypatch):
    wine_a, _, proton_a = _setup_runners_and_prefixes(tmp_path)
    SettingsManager().set(config.USER_CONF_FONT_FOLDER, "/tmp/my-fonts")

    events = []
    console = ConsoleSession()
    editor = PrefixEditorModel(
        console=console,
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("games_changed"),
    )

    # 创建模式路径预览与 32 位可见规则
    editor.openCreate()
    assert editor.mode == "create"
    assert editor.pathPreview == str(config.PREFIXES_DIR / "...")
    editor.set_name("new-vn")
    assert editor.pathPreview == str(config.PREFIXES_DIR / "new-vn")

    opts = editor.runnerOptions
    amd64_idx = opts.index("wine-10.0-amd64")
    wow64_idx = opts.index("wine-10.0-wow64")
    proton_idx = opts.index("GE-Proton9-20")

    editor.set_runner_index(amd64_idx)
    assert editor.threetwopVisible is True
    editor.set_threetwop(True)
    assert editor.threetwop is True

    editor.set_runner_index(wow64_idx)
    assert editor.threetwopVisible is False
    assert editor.threetwop is False

    editor.set_runner_index(proton_idx)
    assert editor.threetwopVisible is False

    # 与旧 CreatePrefixDialog.get_data() 逐键等价
    editor.set_runner_index(amd64_idx)
    editor.set_threetwop(True)
    editor.set_dpi(True)
    editor.set_wayland(True)
    editor.toggleCodec("lavfilters")
    editor.toggleTrick("quartz")
    editor.set_extra_tricks("vcrun2019")

    assert editor.get_data() == {
        "name": "new-vn",
        "runner_path": str(wine_a),
        "codecs": "lavfilters",
        "winetricks": "quartz vcrun2019",
        "dpi": True,
        "wayland": True,
        "32bit": True,
        "fonts": "/tmp/my-fonts",
        "envvar": {},
    }

    # 提交创建 -> 异步队列完成后发出 prefixCreated
    created_names = []
    editor.prefixCreated.connect(created_names.append)
    monkeypatch.setattr(
        PrefixService,
        "plan_create",
        staticmethod(lambda data, ex: (ex.add_task(lambda logger: logger("ok"), {}, "init"), PrefixManager(data["name"]))[1]),
    )
    editor.submit()
    assert editor.visible is False
    assert _wait_until(lambda: created_names == ["new-vn"])

    # 编辑模式：已装项锁定、未知已装 trick 追加末尾、已配置字体默认不勾选但允许重新应用
    editor.openEdit("alpha")
    assert editor.mode == "edit"
    assert editor.threetwopVisible is True
    assert editor.threetwopLocked is True
    assert editor.fontsConfigured is True
    assert editor.fontsChecked is False
    assert any(c["id"] == "lavfilters" and c["checked"] and c["locked"] for c in editor.codecs)
    assert editor.winetricks[-1] == {"id": "custom_verb", "checked": True, "locked": True}

    editor.toggleCodec("lavfilters")
    assert editor.get_data()["codecs"] == ""
    editor.toggleCodec("wmp11")
    editor.toggleTrick("xact")
    editor.set_extra_tricks("d3dcompiler_47")
    editor.set_dpi(False)
    editor.set_name("alpha-v2")

    assert editor.get_data() == {
        "name": "alpha-v2",
        "path": str(config.PREFIXES_DIR / "alpha-v2"),
        "codecs": "wmp11",
        "winetricks": "xact d3dcompiler_47",
        "dpi": False,
        "wayland": False,
        "envvar": {},
    }
    editor.set_fonts_checked(True)
    assert editor.get_data()["fonts"] == "/tmp/my-fonts"

    # 无任务改名编辑：不打开控制台，直接 before_mutation -> finalize -> games_changed
    editor.openEdit("zeta")
    editor.set_name("zeta-new")
    renamed_events = []
    editor.prefixRenamed.connect(renamed_events.append)
    editor.submit()
    assert console.visible is False
    assert renamed_events == ["zeta-new"]
    assert events == ["before", "games_changed"]
    assert PrefixManager.get_prefix_info("zeta-new") is not None


def test_game_editor_open_create_prefix_selects_new_prefix(qapp, tmp_path, monkeypatch):
    _setup_runners_and_prefixes(tmp_path)
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)

    console = ConsoleSession()
    prefix_editor = PrefixEditorModel(console=console)
    vm = GameEditorViewModel(
        platform=PlatformProfile("full", frozenset(Feature)),
        console=console,
        prefix_editor=prefix_editor,
        session_service=GameSessionService.get_instance(),
        process_manager=GameProcessManager.get_instance(),
    )
    vm.startCreate()
    assert vm.prefix == ""

    # 取消一次创建后，外部再创建不会误改当前游戏
    vm.openCreatePrefix()
    assert prefix_editor.visible is True
    prefix_editor.cancel()
    assert vm._awaiting_create_prefix is None

    # 从检查器发起新建并完成创建后自动选中新 prefix
    vm.openCreatePrefix()
    assert prefix_editor.visible is True
    prefix_editor.set_name("brand-new")
    monkeypatch.setattr(
        PrefixService,
        "plan_create",
        staticmethod(
            lambda data, ex: (
                config.PREFIXES_DATA.write_text(
                    json.dumps(
                        {
                            **PrefixManager.get_prefix_json(),
                            "brand-new": {
                                "name": "brand-new",
                                "path": str(config.PREFIXES_DIR / "brand-new"),
                                "runner": data["runner_path"],
                                "type": "wine",
                            },
                        }
                    ),
                    encoding="utf-8",
                ),
                ex.add_task(lambda logger: logger("created"), {}, "create"),
                PrefixManager("brand-new"),
            )[2]
        ),
    )
    prefix_editor.submit()
    assert _wait_until(lambda: vm.prefix == "brand-new")

    # 创建期间检查器已关闭，完成后不再改写任何游戏
    applied = []
    monkeypatch.setattr(vm, "setPrefix", applied.append)
    vm.openCreatePrefix()
    vm.close()
    prefix_editor.prefixCreated.emit("brand-new")
    assert vm._awaiting_create_prefix is None
    assert applied == []


def test_prefix_rename_keeps_selection_and_reports_finalize_error(qapp, tmp_path, monkeypatch):
    _setup_runners_and_prefixes(tmp_path)
    console = ConsoleSession()
    editor = PrefixEditorModel(console=console)
    prefixes = PrefixesViewModel()
    editor.prefixesChanged.connect(prefixes.refresh)
    editor.prefixRenamed.connect(prefixes.select)
    prefixes.refresh()
    prefixes.select("zeta")
    assert prefixes.selectedName == "zeta"

    editor.openEdit("zeta")
    editor.set_name("zeta-renamed")
    editor.submit()
    assert prefixes.selectedName == "zeta-renamed"

    errors = []
    editor.errorOccurred.connect(lambda title, text: errors.append(text))

    def _fail(_manager):
        raise RuntimeError("Prefix saving failed: disk full")

    monkeypatch.setattr(PrefixService, "finalize_edit", staticmethod(_fail))
    editor.openEdit("zeta-renamed")
    editor.submit()
    assert errors == ["Prefix saving failed: disk full"]
    assert editor.visible is False


def test_prefix_editor_locale_warning_cached_and_non_blocking(qapp, tmp_path, monkeypatch):
    _setup_runners_and_prefixes(tmp_path)
    calls = []

    def _fake_locales():
        calls.append(1)
        return {"c", "c.utf8", "en_us.utf8"}

    monkeypatch.setattr("viewmodels.prefix_editor_vm.get_system_locales", _fake_locales)

    editor = PrefixEditorModel(console=ConsoleSession())
    editor.openCreate()
    assert editor.localeWarning == ""
    assert len(calls) == 1

    # 切换存在缺失 locale 的环境变量项，不应重复调用 get_system_locales
    ja_item = next(
        (item for item in editor.envVars if item["key"] == "LANG" and "ja_JP" in item["value"]),
        None,
    )
    assert ja_item is not None
    editor.toggleEnvVar(ja_item["id"])
    assert "ja_JP" in editor.localeWarning
    _ = editor.localeWarning
    _ = editor.localeWarning
    assert len(calls) == 1
    assert editor.canSubmit is False
    editor.set_name("valid-with-warn")
    assert editor.canSubmit is True

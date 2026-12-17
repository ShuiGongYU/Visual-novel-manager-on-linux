import json

from core import config
from core.game_manager import GameManager
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.console_vm import ConsoleSession
from viewmodels.game_editor_vm import GameEditorViewModel
from viewmodels.game_events import GameEvents
from viewmodels.library_vm import LibraryViewModel
from viewmodels.prefix_editor_vm import PrefixEditorModel
from viewmodels.prefixes_vm import PrefixesViewModel
from viewmodels.savedata_management_vm import SavedataManagementModel


def test_game_events_refreshes_library_and_reloads_inspector_on_prefix_and_savedata_writes(
    qapp, tmp_path, monkeypatch
):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)

    pfx_dir = config.PREFIXES_DIR / "wine-old"
    pfx_dir.mkdir(parents=True)
    runner_dir = config.WINE_RUNNERS_DIR / "wine-10.0"
    (runner_dir / "bin").mkdir(parents=True)
    (runner_dir / "bin" / "wine").touch()
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "wine-old": {
                    "name": "wine-old",
                    "type": "wine",
                    "path": str(pfx_dir),
                    "runner": str(runner_dir),
                    "update_date": "2026-12-01 10:00:00",
                }
            }
        ),
        encoding="utf-8",
    )
    save_dir = tmp_path / "saves" / "clannad"
    save_dir.mkdir(parents=True)
    GameManager.add_game(str(tmp_path / "clannad.exe"), "CLANNAD", "wine-old", "v4")

    events = GameEvents()
    console = ConsoleSession()
    library_vm = LibraryViewModel(events=events)
    game_editor = GameEditorViewModel(events=events, console=console)
    prefix_editor = PrefixEditorModel(
        console=console,
        before_mutation=game_editor.flush,
        games_changed=events.gamesChanged.emit,
    )
    prefixes_vm = PrefixesViewModel(
        before_mutation=game_editor.flush,
        games_changed=events.gamesChanged.emit,
    )
    savedata_vm = SavedataManagementModel(
        before_mutation=game_editor.flush,
        games_changed=events.gamesChanged.emit,
        settings_file=tmp_path / "savedata.ini",
    )
    events.gamesChanged.connect(prefixes_vm.refresh)

    game_editor.load("CLANNAD")
    assert game_editor.gdrive is False
    assert library_vm.selectedGame == {}
    library_vm.set_selected_name("CLANNAD")
    assert library_vm.selectedGame["prefix"] == "wine-old"

    refreshes = []
    library_vm.selectedGameChanged.connect(lambda: refreshes.append("lib"))

    # 存档管理启用云同步与配置目录并通过 GameEvents 广播 -> 检查器重载且库已触发刷新
    savedata_vm.setGdrive("CLANNAD", True)
    assert GameManager.get_game("CLANNAD").gdrive is True
    assert game_editor.gdrive is True
    assert refreshes

    savedata_vm.applyConfig(
        "CLANNAD",
        {
            "version": 1,
            "mode": "folders",
            "folders": [{"path": str(save_dir), "excluded": [], "source_id": "primary"}],
            "file_groups": [],
        },
    )
    assert game_editor.savedataSummary == "1 folders (0 excluded)"

    # Prefix 改名写回游戏记录并广播 -> 库中显示新 prefix，前缀页同步更新
    prefix_editor.openEdit("wine-old")
    prefix_editor.set_name("wine-renamed")
    prefix_editor.submit()
    assert library_vm.selectedGame["prefix"] == "wine-renamed"
    assert prefixes_vm.data(prefixes_vm.index(0, 0), PrefixesViewModel.NameRole) == "wine-renamed"

    # 删除 Prefix 后广播刷新，前缀页为空
    prefixes_vm.select("wine-renamed")
    prefixes_vm.deleteSelected()
    assert prefixes_vm.count == 0

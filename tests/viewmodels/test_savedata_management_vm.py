import json

from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.metadata.detail import GameDetail
from core.metadata.detail_store import DetailStore
from core.platform_profile import Feature, PlatformProfile
from core.savedata_manager import SavedataManager
from core.settings_manager import SettingsManager
from services.savedata_sync_service import SavedataSyncService
from services.settings_service import SettingsService
from services.tracking_sync_service import TrackingSyncService
from viewmodels.savedata_management_vm import SavedataManagementModel


def _folders_config(*paths, excluded=()):
    return {
        "version": 1,
        "mode": "folders",
        "folders": [
            {"path": str(path), "excluded": list(excluded) if i == 0 else [], "source_id": "primary" if i == 0 else f"s{i}"}
            for i, path in enumerate(paths)
        ],
        "file_groups": [],
    }


def _setup_games(tmp_path):
    prefix_a = tmp_path / "pfx_a"
    prefix_b = tmp_path / "pfx_b"
    prefix_a.mkdir()
    prefix_b.mkdir()
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "pfx_a": {"name": "pfx_a", "type": "wine", "path": str(prefix_a), "runner": ""},
                "pfx_b": {"name": "pfx_b", "type": "wine", "path": str(prefix_b), "runner": ""},
            }
        ),
        encoding="utf-8",
    )
    inside = prefix_a / "drive_c" / "users" / "steamuser" / "Documents" / "Alpha"
    inside.mkdir(parents=True)
    (inside / "slot1.dat").write_text("save", encoding="utf-8")
    outside = tmp_path / "saves" / "beta"
    outside.mkdir(parents=True)

    GameManager.add_game(str(tmp_path / "alpha.exe"), "Alpha", "pfx_a", "v1")
    GameManager.add_game(str(tmp_path / "beta.exe"), "Beta", "pfx_a", "v2")
    GameManager.add_game(str(tmp_path / "gamma.exe"), "Gamma", "pfx_b", "v3")
    GameManager.update_game("Alpha", {"savedata": _folders_config(inside), "last_played": "2026-12-16 10:00:00"})
    GameManager.update_game("Beta", {"savedata": _folders_config(outside), "last_played": "2026-12-15 10:00:00", "gdrive": True})
    GameManager.update_game("Gamma", {"last_played": "2026-12-01 10:00:00"})
    return inside, outside


def _make(**kwargs):
    return SavedataManagementModel(settings_file=kwargs.pop("settings_file", None) or (config.DATA_DIR / "ui.ini"), **kwargs)


def _names(model):
    return [row["name"] for row in model.rows]


def test_rows_summary_prefix_copy_flag_and_default_order(qapp, tmp_path):
    inside, outside = _setup_games(tmp_path)
    GameManager.update_game(
        "Gamma",
        {"savedata": _folders_config(tmp_path / "g1", tmp_path / "g2", excluded=["a.tmp", "b.tmp"])},
    )
    model = _make()

    assert _names(model) == ["Alpha", "Beta", "Gamma"]
    rows = {row["name"]: row for row in model.rows}
    assert rows["Alpha"]["summary"] == str(inside)
    assert rows["Alpha"]["prefix"] == "pfx_a"
    assert rows["Alpha"]["canCopy"] is True
    assert rows["Beta"]["canCopy"] is False
    assert rows["Beta"]["gdrive"] is True
    assert rows["Gamma"]["summary"] == "2 folders (2 excluded)"
    assert model.hasPrefixColumn is True
    assert model.tableModel.columnCount() == 4
    assert model.tableModel.rowCount() == 3

    GameManager.update_game(
        "Beta",
        {
            "savedata": {
                "version": 1,
                "mode": "files",
                "folders": [],
                "file_groups": [{"root": str(outside), "files": ["a.sav", "b.sav"], "source_id": "primary"}],
            }
        },
    )
    model.refresh()
    assert {row["name"]: row for row in model.rows}["Beta"]["summary"] == "2 selected files"

    no_prefix = _make(platform=PlatformProfile("test", frozenset()))
    assert no_prefix.hasPrefixColumn is False
    assert no_prefix.tableModel.columnCount() == 3


def test_filter_and_sort_by_columns(qapp, tmp_path):
    _setup_games(tmp_path)
    model = _make()

    model.filterText = "ALP"
    assert _names(model) == ["Alpha"]
    model.filterText = ""
    assert _names(model) == ["Alpha", "Beta", "Gamma"]

    model.sortByColumn(0, False)
    assert _names(model) == ["Gamma", "Beta", "Alpha"]
    assert model.sortKey == "name"
    assert model.sortAscending is False

    model.sortByColumn(2, True)
    assert model.sortKey == "prefix"
    assert [row["prefix"] for row in model.rows] == ["pfx_a", "pfx_a", "pfx_b"]

    model.sortByColumn(3, True)
    assert model.sortKey == "gdrive"
    assert _names(model)[-1] == "Beta"

    model.sortByColumn(9, True)
    assert model.sortKey == "gdrive"

    # 无 prefix 列时第三列是 gdrive
    no_prefix = _make(platform=PlatformProfile("test", frozenset({Feature.SAVEDATA})))
    no_prefix.sortByColumn(2, True)
    assert no_prefix.sortKey == "gdrive"


def test_apply_config_recomputes_savedata_path_and_hook_order(qapp, tmp_path):
    _setup_games(tmp_path)
    events = []
    model = _make(
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("after"),
    )
    target = tmp_path / "new_saves"
    target.mkdir()

    cfg = _folders_config(target)
    model.applyConfig("Gamma", cfg)

    card = GameManager.get_game("Gamma")
    assert card.savedata_path == str(target)
    assert card.savedata.folders[0].path == str(target)
    assert {row["name"]: row for row in model.rows}["Gamma"]["summary"] == str(target)
    assert events == ["before", "after"]
    assert model.configFor("Gamma")["folders"][0]["path"] == str(target)

    # 游戏不存在时报错且不触发 games_changed
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(title))
    events.clear()
    model.applyConfig("Ghost", cfg)
    assert errors == ["Error"]
    assert events == ["before"]


def test_auto_detect_success_and_failure(qapp, tmp_path, monkeypatch):
    _setup_games(tmp_path)
    detected = tmp_path / "found"
    detected.mkdir()
    events = []
    model = _make(
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("after"),
    )
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append((title, text)))

    monkeypatch.setattr(SavedataManager, "auto_detect_savedata_folder", staticmethod(lambda data: str(detected)))
    model.autoDetect("Gamma")
    card = GameManager.get_game("Gamma")
    assert card.savedata.folders[0].path == str(detected)
    assert card.savedata.folders[0].source_id == "primary"
    assert events == ["before", "after"]
    assert errors == []

    events.clear()
    monkeypatch.setattr(SavedataManager, "auto_detect_savedata_folder", staticmethod(lambda data: None))
    model.autoDetect("Beta")
    assert errors == [("Savedata Not Found", "Couldn't auto-detect the savedata folder for 'Beta'. Fill it in manually.")]
    assert events == ["before"]


def test_copy_to_prefix_asks_before_overwriting(qapp, tmp_path):
    inside, _ = _setup_games(tmp_path)
    model = _make()
    prompts = []
    model.confirmOverwrite.connect(lambda name, prefix: prompts.append((name, prefix)))
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append(text))

    assert model.prefixNames() == ["pfx_a", "pfx_b"]

    model.copyToPrefix("Alpha", "pfx_b", False)
    copied = (
        tmp_path / "pfx_b" / "drive_c" / "users" / "steamuser" / "Documents" / "Alpha" / "slot1.dat"
    )
    assert copied.read_text(encoding="utf-8") == "save"
    assert prompts == []

    (inside / "slot1.dat").write_text("newer", encoding="utf-8")
    model.copyToPrefix("Alpha", "pfx_b", False)
    assert prompts == [("Alpha", "pfx_b")]
    assert copied.read_text(encoding="utf-8") == "save"

    model.copyToPrefix("Alpha", "pfx_b", True)
    assert copied.read_text(encoding="utf-8") == "newer"
    assert errors == []

    model.copyToPrefix("Alpha", "missing_prefix", False)
    assert len(errors) == 1


def test_set_gdrive_persists_and_hook_order(qapp, tmp_path):
    _setup_games(tmp_path)
    events = []
    model = _make(
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("after"),
    )

    model.setGdrive("Gamma", True)
    assert GameManager.get_game("Gamma").gdrive is True
    assert {row["name"]: row for row in model.rows}["Gamma"]["gdrive"] is True
    model.setGdrive("Gamma", False)
    assert GameManager.get_game("Gamma").gdrive is False
    assert events == ["before", "after", "before", "after"]


def test_validate_exclusions_returns_relative_paths_or_error(qapp, tmp_path):
    _setup_games(tmp_path)
    model = _make()
    folder = tmp_path / "saves" / "beta"
    (folder / "sub").mkdir(parents=True, exist_ok=True)
    inside = folder / "sub" / "a.tmp"
    inside.write_text("x", encoding="utf-8")
    outside = tmp_path / "other.tmp"
    outside.write_text("x", encoding="utf-8")

    ok = model.validateExclusions(str(folder), [inside.as_uri(), inside.as_uri()])
    assert ok == {"ok": True, "files": ["sub/a.tmp"], "error": ""}
    bad = model.validateExclusions(str(folder), [outside.as_uri()])
    assert bad["ok"] is False
    assert bad["error"] == "Excluded files must be inside the selected folder."
    assert model.validateExclusions("", [])["ok"] is False


class _FakeSavedataSync(QObject):
    gdrive_sync_succeeded = Signal(str, dict)
    gdrive_sync_failed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.calls = []

    def start_gdrive_sync(self, name, game_data, conflict_resolution="defer"):
        self.calls.append((name, conflict_resolution))


class _FakeTrackingSync(QObject):
    gdrive_sync_succeeded = Signal(object, dict)
    gdrive_sync_failed = Signal(object, str)

    def __init__(self):
        super().__init__()
        self.calls = []

    def start_gdrive_sync(self, game_or_path):
        self.calls.append(game_or_path)


def _install_sync_fakes(monkeypatch):
    savedata = _FakeSavedataSync()
    tracking = _FakeTrackingSync()
    monkeypatch.setattr(SavedataSyncService, "get_instance", classmethod(lambda cls: savedata))
    monkeypatch.setattr(TrackingSyncService, "get_instance", classmethod(lambda cls: tracking))
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})
    return savedata, tracking


def test_sync_now_runs_savedata_then_tracking_steps(qapp, tmp_path, monkeypatch):
    _setup_games(tmp_path)
    savedata, tracking = _install_sync_fakes(monkeypatch)
    events = []
    model = _make(
        before_mutation=lambda: events.append("before"),
        games_changed=lambda: events.append("after"),
    )
    texts = []
    model.syncTextChanged.connect(lambda: texts.append(model.syncText))

    model.syncNow("Beta")
    assert model.busy is True
    assert savedata.calls == [("Beta", "defer")]
    assert model.syncText == "Syncing save data with Google Drive..."

    # 同步期间重复发起被忽略
    model.syncNow("Alpha")
    assert savedata.calls == [("Beta", "defer")]

    savedata.gdrive_sync_succeeded.emit("Beta", {"deferred_conflicts": []})
    assert tracking.calls == [str(tmp_path / "beta.exe")]
    assert model.syncText == "Syncing time tracking data..."

    tracking.gdrive_sync_succeeded.emit(str(tmp_path / "beta.exe"), {})
    assert model.busy is False
    assert model.syncText == ""
    assert events == ["before", "after"]
    assert texts[-1] == ""


def test_sync_now_conflict_answer_resyncs_with_chosen_side(qapp, tmp_path, monkeypatch):
    _setup_games(tmp_path)
    savedata, tracking = _install_sync_fakes(monkeypatch)
    model = _make()
    prompts = []
    model.conflictPrompt.connect(lambda rid, name, conflicts: prompts.append((rid, name, conflicts)))

    model.syncNow("Beta")
    savedata.gdrive_sync_succeeded.emit("Beta", {"deferred_conflicts": [{"rel_path": "a.sav", "local_mtime": 1, "remote_mtime": 2}]})
    assert len(prompts) == 1
    assert prompts[0][1] == "Beta"
    assert prompts[0][2][0]["rel_path"] == "a.sav"

    model.answerConflict(prompts[0][0], "prefer_local")
    assert savedata.calls == [("Beta", "defer"), ("Beta", "prefer_local")]
    # 同一请求重复答复无效
    model.answerConflict(prompts[0][0], "prefer_remote")
    assert savedata.calls[-1] == ("Beta", "prefer_local")

    savedata.gdrive_sync_succeeded.emit("Beta", {"deferred_conflicts": []})
    tracking.gdrive_sync_succeeded.emit(str(tmp_path / "beta.exe"), {})
    assert model.busy is False


def test_sync_now_cancel_failure_and_disabled_settings(qapp, tmp_path, monkeypatch):
    _setup_games(tmp_path)
    savedata, tracking = _install_sync_fakes(monkeypatch)
    model = _make()
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append((title, text)))

    # 用户取消冲突：流程结束，不再进入时长同步
    prompts = []
    model.conflictPrompt.connect(lambda rid, name, conflicts: prompts.append(rid))
    model.syncNow("Beta")
    savedata.gdrive_sync_succeeded.emit("Beta", {"deferred_conflicts": [{"rel_path": "a", "local_mtime": 1, "remote_mtime": 1}]})
    model.answerConflict(prompts[0], "cancel")
    assert model.busy is False
    assert tracking.calls == []
    assert errors == []

    # 同步失败：弹出错误且不继续
    model.syncNow("Beta")
    savedata.gdrive_sync_failed.emit("Beta", "network down")
    assert model.busy is False
    assert errors == [("Sync Failed", "Cloud sync failed:\n\nnetwork down")]

    # 存档管理未启用时直接拒绝，避免流程悬挂
    SettingsManager().set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: False})
    calls_before = len(savedata.calls)
    model.syncNow("Beta")
    assert model.busy is False
    assert len(savedata.calls) == calls_before
    assert errors[-1][0] == "Gdrive Sync Failed"


def test_window_geometry_roundtrip_and_request_signal(qapp, tmp_path):
    model = _make(settings_file=tmp_path / "geom.ini")
    assert model.restoreGeometry() == {"width": 0, "height": 0}
    model.saveGeometry(0, 300)
    assert model.restoreGeometry() == {"width": 0, "height": 0}

    model.saveGeometry(1000, 640)
    again = _make(settings_file=tmp_path / "geom.ini")
    assert again.restoreGeometry() == {"width": 1000, "height": 640}

    hits = []
    model.windowRequested.connect(lambda: hits.append(True))
    model.requestWindow()
    assert hits == [True]


def test_savedata_table_shows_matched_title_but_keeps_name_key(qapp, tmp_path):
    _setup_games(tmp_path)
    detail_id = DetailStore().save("", GameDetail(source_values={"en_title": {"vndb": "Zeta Title"}}))
    GameManager.update_game("Alpha", {"detail_id": detail_id})
    SettingsService.write(SettingsManager(), "metadata.title_language", "en")

    model = _make()
    model.refresh()
    model.sortByColumn(0, True)
    table = model.tableModel
    titles = [table.data(table.index(r, 0)) for r in range(table.rowCount())]
    names = [table.data(table.index(r, 0), table.NameRole) for r in range(table.rowCount())]
    assert titles == ["Beta", "Gamma", "Zeta Title"]
    assert names == ["Beta", "Gamma", "Alpha"]

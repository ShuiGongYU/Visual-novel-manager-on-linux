from PySide6.QtCore import QObject, Signal

import services.savedata_sync_service as savedata_sync_mod
import services.tracking_sync_service as tracking_sync_mod
from core import config
from core.settings_manager import SettingsManager
from services.savedata_sync_service import SavedataSyncService
from services.tracking_sync_service import TrackingSyncService


class _FakeSavedataWorker(QObject):
    sync_succeeded = Signal(str, dict)
    sync_failed = Signal(str, str)
    finished = Signal()

    created = []

    def __init__(self, game_data: dict, conflict_resolution: str = "defer"):
        super().__init__()
        self.game_data = game_data
        self.conflict_resolution = conflict_resolution
        self.started = False
        _FakeSavedataWorker.created.append(self)

    def start(self):
        self.started = True


class _FakeTrackingWorker(QObject):
    sync_succeeded = Signal(object, dict)
    sync_failed = Signal(object, str)
    finished = Signal()

    created = []

    def __init__(self, game_or_path):
        super().__init__()
        self.game_or_path = game_or_path
        self.started = False
        _FakeTrackingWorker.created.append(self)

    def start(self):
        self.started = True


def _enable_savedata():
    sm = SettingsManager()
    sm.set(config.USER_CONF_SAVEDATA, {config.USER_CONF_SAVEDATA_ENABLED: True})


def test_savedata_sync_disabled_does_not_start_worker(qapp, monkeypatch):
    _FakeSavedataWorker.created.clear()
    monkeypatch.setattr(SavedataSyncService, "_instance", None)
    monkeypatch.setattr(savedata_sync_mod, "GdriveSyncWorker", _FakeSavedataWorker)

    service = SavedataSyncService.get_instance()
    service.start_gdrive_sync("GameA", {"name": "GameA"})

    assert _FakeSavedataWorker.created == []


def test_savedata_sync_skips_duplicate_and_forwards_signals(qapp, monkeypatch):
    _FakeSavedataWorker.created.clear()
    _enable_savedata()
    monkeypatch.setattr(SavedataSyncService, "_instance", None)
    monkeypatch.setattr(savedata_sync_mod, "GdriveSyncWorker", _FakeSavedataWorker)

    service = SavedataSyncService.get_instance()
    succeeded = []
    failed = []
    service.gdrive_sync_succeeded.connect(lambda n, r: succeeded.append((n, r)))
    service.gdrive_sync_failed.connect(lambda n, e: failed.append((n, e)))

    service.start_gdrive_sync("GameA", {"name": "GameA"})
    service.start_gdrive_sync("GameA", {"name": "GameA"})
    assert len(_FakeSavedataWorker.created) == 1
    worker = _FakeSavedataWorker.created[0]
    assert worker.started is True

    worker.sync_succeeded.emit("GameA", {"status": "ok"})
    worker.sync_failed.emit("GameA", "err")
    worker.finished.emit()

    assert succeeded == [("GameA", {"status": "ok"})]
    assert failed == [("GameA", "err")]
    assert "GameA" not in service._gdrive_sync_workers


def test_tracking_sync_skips_duplicate_and_forwards_signals(qapp, monkeypatch):
    _FakeTrackingWorker.created.clear()
    monkeypatch.setattr(TrackingSyncService, "_instance", None)
    monkeypatch.setattr(tracking_sync_mod, "TrackingSyncWorker", _FakeTrackingWorker)

    service = TrackingSyncService.get_instance()
    succeeded = []
    failed = []
    service.gdrive_sync_succeeded.connect(lambda g, r: succeeded.append((g, r)))
    service.gdrive_sync_failed.connect(lambda g, e: failed.append((g, e)))

    service.start_gdrive_sync("vn.exe")
    service.start_gdrive_sync("vn.exe")
    assert len(_FakeTrackingWorker.created) == 1
    worker = _FakeTrackingWorker.created[0]
    assert worker.started is True

    worker.sync_succeeded.emit("vn.exe", {"status": "uploaded"})
    worker.sync_failed.emit("vn.exe", "boom")
    worker.finished.emit()

    assert succeeded == [("vn.exe", {"status": "uploaded"})]
    assert failed == [("vn.exe", "boom")]
    assert "vn.exe" not in service._gdrive_sync_workers

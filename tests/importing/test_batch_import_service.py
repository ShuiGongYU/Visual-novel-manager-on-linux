import json
import time

from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.importing.models import GameSource, ImportCandidate, ScanItemStatus, SourceType
from core.importing.repositories import ScanResultRepository
from core.model.game_card import GameCard
from services.importing.batch_import_service import BatchImportService
from services.importing.import_pipeline import ImportOptions


def _wait_until(predicate, timeout_ms: int = 4000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _create_prefix(name: str = "SharedWine") -> None:
    pfx_dir = config.PREFIXES_DIR / name
    pfx_dir.mkdir(parents=True, exist_ok=True)
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                name: {
                    "name": name,
                    "path": str(pfx_dir),
                    "runner": "/runners/wine",
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )


def _make_candidate(tmp_path, folder: str, vndb: str = "") -> ImportCandidate:
    game_dir = tmp_path / folder
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / "game.exe"
    exe.write_bytes(b"exe")
    return ImportCandidate(
        source_id="adhoc",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(game_dir),
        executable_path=str(exe),
        candidate_executables=[str(exe)],
        raw_name=folder,
        clean_name=folder,
        vndb_id=vndb,
        game_data={"name": folder, "path": str(exe)},
    )


def test_batch_import_service_imports_selected_and_saves_report(qapp, tmp_path):
    _create_prefix("SharedWine")
    cand1 = _make_candidate(tmp_path, "Alpha")
    cand2 = _make_candidate(tmp_path, "Beta")
    cand3 = _make_candidate(tmp_path, "SkippedGame")

    service = BatchImportService()
    completed = []
    progress = []
    service.progressChanged.connect(lambda c, t, n: progress.append((c, t, n)))
    service.importCompleted.connect(lambda res, cancelled: completed.append((res, cancelled)))

    started = service.start_import(
        [(cand1, True), (cand2, True), (cand3, False)],
        prefix_name="SharedWine",
        source_id="adhoc",
        source_name="BatchLib",
        options=ImportOptions(auto_fetch_metadata=False, save_local_meta=True),
    )
    assert started is True
    assert _wait_until(lambda: len(completed) == 1 and not service.running)

    result, cancelled = completed[0]
    assert cancelled is False
    assert result.success_count == 2
    assert result.skipped_count == 1
    assert GameManager.get_game("Alpha") is not None
    assert GameManager.get_game("Beta") is not None
    assert GameManager.get_game("SkippedGame") is None
    assert (tmp_path / "Alpha" / ".vnmanager" / "meta.json").is_file()
    assert ScanResultRepository.get_result("adhoc_batch") is not None
    assert progress[-1][0] == 2 and progress[-1][1] == 2


def test_batch_import_service_can_cancel(qapp, tmp_path, monkeypatch):
    _create_prefix("SharedWine")
    cands = [_make_candidate(tmp_path, f"Game{i}") for i in range(6)]
    service = BatchImportService()
    completed = []
    service.importCompleted.connect(lambda res, cancelled: completed.append((res, cancelled)))

    orig_register = __import__(
        "services.importing.import_pipeline", fromlist=["GameImportPipeline"]
    ).GameImportPipeline.register_game_atomic

    def _slow_register(cand, opts):
        time.sleep(0.05)
        if cand.clean_name == "Game1":
            service.cancel()
        return orig_register(cand, opts)

    monkeypatch.setattr(
        "services.importing.import_pipeline.GameImportPipeline.register_game_atomic",
        _slow_register,
    )

    assert service.start_import(
        [(c, True) for c in cands],
        prefix_name="SharedWine",
        options=ImportOptions(auto_fetch_metadata=False, save_local_meta=False),
    )
    assert _wait_until(lambda: len(completed) == 1 and not service.running)

    result, cancelled = completed[0]
    assert cancelled is True
    assert any(item.status == ScanItemStatus.SKIPPED for item in result.items)

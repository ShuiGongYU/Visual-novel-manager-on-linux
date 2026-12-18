import time

from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.importing.models import ImportCandidate, SourceType
from services.importing.adhoc_scan_service import AdHocScanService
from services.importing.import_pipeline import GameImportPipeline, ImportConflictKind
from services.managed_thread import ManagedThread


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def test_build_conflict_index_matches_check_conflict_and_queries_once(tmp_path, monkeypatch):
    exe1 = tmp_path / "Game1" / "g1.exe"
    exe2 = tmp_path / "Game2" / "g2.exe"
    exe3 = tmp_path / "Game3" / "g3.exe"
    for p in (exe1, exe2, exe3):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"MZ")

    GameManager.add_game(str(exe1), "Alpha", config.NATIVE_PREFIX_NAME, "v100")
    GameManager.add_game(str(exe2), "Beta", config.NATIVE_PREFIX_NAME, "v200")

    list_calls = []
    real_list_games = GameManager.list_games

    def spy_list_games():
        list_calls.append(True)
        return real_list_games()

    monkeypatch.setattr(GameManager, "list_games", staticmethod(spy_list_games))

    index = GameImportPipeline.build_conflict_index()
    assert len(list_calls) == 1

    samples = [
        ImportCandidate(
            source_id="s",
            source_type=SourceType.LOCAL_FOLDER,
            root_dir=str(exe1.parent),
            executable_path=str(exe1),
            raw_name="OtherName",
            clean_name="OtherName",
            vndb_id="v999",
        ),
        ImportCandidate(
            source_id="s",
            source_type=SourceType.LOCAL_FOLDER,
            root_dir=str(exe3.parent),
            executable_path=str(exe3),
            raw_name="Gamma",
            clean_name="Gamma",
            vndb_id="V200",
        ),
        ImportCandidate(
            source_id="s",
            source_type=SourceType.LOCAL_FOLDER,
            root_dir=str(exe3.parent),
            executable_path=str(exe3),
            raw_name="Alpha",
            clean_name="Alpha",
            vndb_id="",
        ),
        ImportCandidate(
            source_id="s",
            source_type=SourceType.LOCAL_FOLDER,
            root_dir=str(exe3.parent),
            executable_path=str(exe3),
            raw_name="BrandNew",
            clean_name="BrandNew",
            vndb_id="v999",
        ),
    ]

    expected = [
        (ImportConflictKind.PATH_EXISTS, "Alpha"),
        (ImportConflictKind.VNDB_EXISTS, "Beta"),
        (ImportConflictKind.NAME_ONLY, "Alpha"),
        (ImportConflictKind.NONE, ""),
    ]

    for cand, exp in zip(samples, expected):
        assert GameImportPipeline.check_conflict(cand, index=index) == exp
        # 不传入 index 时行为一致
        assert GameImportPipeline.check_conflict(cand) == exp


def test_adhoc_scan_service_batches_candidates_with_conflicts_and_supports_cancel(qapp, tmp_path):
    lib = tmp_path / "EDrive"
    for name in ("GameOne", "GameTwo", "GameThree"):
        d = lib / name
        d.mkdir(parents=True)
        (d / f"{name}.exe").write_bytes(b"MZ")

    existing_exe = lib / "GameOne" / "GameOne.exe"
    GameManager.add_game(str(existing_exe), "GameOne", config.NATIVE_PREFIX_NAME, "")

    svc = AdHocScanService()
    batches = []
    completed = []
    svc.candidatesBatch.connect(batches.extend)
    svc.scanCompleted.connect(completed.append)

    svc.scan_folder(str(lib), default_prefix=config.NATIVE_PREFIX_NAME)
    assert _wait_until(lambda: len(completed) == 1 and not svc.running)
    assert _wait_until(lambda: not svc._live_workers)

    assert len(batches) == 3
    by_name = {cand.clean_name: (prefix, conflict, game) for cand, prefix, conflict, game in batches}
    assert by_name["GameOne"] == (config.NATIVE_PREFIX_NAME, str(ImportConflictKind.PATH_EXISTS), "GameOne")
    assert by_name["GameTwo"] == (config.NATIVE_PREFIX_NAME, str(ImportConflictKind.NONE), "")

    # 验证取消能正常中止并清理 running 状态
    svc2 = AdHocScanService()
    cancelled = []
    svc2.scanCancelled.connect(cancelled.append)
    svc2.scan_folder(str(lib))
    svc2.cancel()
    assert _wait_until(lambda: not svc2.running)
    assert _wait_until(lambda: not svc2._live_workers)
    for thread in list(ManagedThread._registry):
        assert thread.wait(3000)

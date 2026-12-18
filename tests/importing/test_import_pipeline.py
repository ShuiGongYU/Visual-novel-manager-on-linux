import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.importing.models import EnvironmentMode, EnvironmentPlan, ImportCandidate, SourceType
from core.importing.scanners.single_scanner import SinglePathScanner
from core.settings_manager import SettingsManager
from services.importing.import_pipeline import (
    GameImportPipeline,
    ImportConflictKind,
    ImportOptions,
)
from services.task_queue import TaskQueue


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def test_import_pipeline_three_tier_conflict_detection(tmp_path):
    exe_a = tmp_path / "GameA" / "game.exe"
    exe_a.parent.mkdir(parents=True, exist_ok=True)
    exe_a.write_bytes(b"exe")

    exe_b = tmp_path / "GameB" / "game.exe"
    exe_b.parent.mkdir(parents=True, exist_ok=True)
    exe_b.write_bytes(b"exe")

    GameManager.add_game(str(exe_a), "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")

    # 1. 路径一致优先判定为 PATH_EXISTS（即便名字和 VNDB 不同）
    cand_path = ImportCandidate(
        source_id="s1",
        source_type=SourceType.SINGLE_PATH,
        root_dir=str(exe_a.parent),
        executable_path=str(exe_a),
        clean_name="Different Name",
        vndb_id="v999",
    )
    assert GameImportPipeline.check_conflict(cand_path) == (
        ImportConflictKind.PATH_EXISTS,
        "CLANNAD",
    )

    # 2. 路径不同但 VNDB 一致 -> VNDB_EXISTS
    cand_vndb = ImportCandidate(
        source_id="s1",
        source_type=SourceType.SINGLE_PATH,
        root_dir=str(exe_b.parent),
        executable_path=str(exe_b),
        clean_name="CLANNAD Full Voice",
        vndb_id="v4",
    )
    assert GameImportPipeline.check_conflict(cand_vndb) == (
        ImportConflictKind.VNDB_EXISTS,
        "CLANNAD",
    )

    # 3. 路径和 VNDB 都不同但名称相同 -> NAME_ONLY
    cand_name = ImportCandidate(
        source_id="s1",
        source_type=SourceType.SINGLE_PATH,
        root_dir=str(exe_b.parent),
        executable_path=str(exe_b),
        clean_name="CLANNAD",
        vndb_id="v1234",
    )
    assert GameImportPipeline.check_conflict(cand_name) == (
        ImportConflictKind.NAME_ONLY,
        "CLANNAD",
    )

    # 4. 均不冲突 -> NONE
    cand_ok = ImportCandidate(
        source_id="s1",
        source_type=SourceType.SINGLE_PATH,
        root_dir=str(exe_b.parent),
        executable_path=str(exe_b),
        clean_name="Summer Pockets",
        vndb_id="v20424",
    )
    assert GameImportPipeline.check_conflict(cand_ok) == (ImportConflictKind.NONE, "")


def test_import_pipeline_risk_fields_blocking_and_allowance(tmp_path):
    exe = tmp_path / "RiskGame" / "start.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"exe")

    cand = ImportCandidate(
        source_id=SourceType.CONFIG_BUNDLE,
        source_type=SourceType.CONFIG_BUNDLE,
        root_dir=str(exe.parent),
        executable_path=str(exe),
        clean_name="RiskGame",
        vndb_id="v10",
        game_data={
            "name": "RiskGame",
            "path": str(exe),
            "pre_launch_script": "/tmp/evil.sh",
            "pre_launch_script_wait": True,
            "exit_script": "/tmp/cleanup.sh",
            "pre_launch_args": "mangohud",
            "registry_path": "/tmp/hack.reg",
        },
        environment=EnvironmentPlan(
            mode=EnvironmentMode.VIRTUAL,
            prefix_name=config.NATIVE_PREFIX_NAME,
            runner_type=config.NATIVE,
            runner_name=config.NATIVE_PREFIX_NAME,
            runner_installed=True,
            prefix_exists=True,
        ),
        risk_warnings=["包含高风险配置 pre_launch_script"],
    )

    # 未授权高风险字段时校验拦截
    err = GameImportPipeline.validate_candidate(cand, allow_risky_fields=False)
    assert "High-risk" in err
    assert GameImportPipeline.validate_candidate(cand, allow_risky_fields=True) == ""

    # 直接以 allow_risky_fields=False 落盘时应剥离所有高风险字段
    card_safe = GameImportPipeline.register_game_atomic(
        cand,
        ImportOptions(allow_risky_fields=False, auto_fetch_metadata=False, save_local_meta=False),
    )
    assert card_safe.pre_launch_script == ""
    assert card_safe.pre_launch_script_wait is False
    assert card_safe.exit_script == ""
    assert card_safe.pre_launch_args == ""
    assert card_safe.registry_path == ""

    # 删除后以 allow_risky_fields=True 落盘时保留字段
    GameManager.delete_game("RiskGame")
    card_risky = GameImportPipeline.register_game_atomic(
        cand,
        ImportOptions(allow_risky_fields=True, auto_fetch_metadata=False, save_local_meta=False),
    )
    assert card_risky.pre_launch_script == "/tmp/evil.sh"
    assert card_risky.exit_script == "/tmp/cleanup.sh"
    assert card_risky.pre_launch_args == "mangohud"
    assert card_risky.registry_path == "/tmp/hack.reg"


def test_import_pipeline_failure_does_not_pollute_global_env_vars(qapp, tmp_path, monkeypatch):
    exe = tmp_path / "BrokenGame" / "game.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"exe")

    SettingsManager().set(config.USER_CONF_ENV_VARIABLE_LIST, [])

    cand = ImportCandidate(
        source_id=SourceType.CONFIG_BUNDLE,
        source_type=SourceType.CONFIG_BUNDLE,
        root_dir=str(exe.parent),
        executable_path=str(exe),
        clean_name="BrokenGame",
        game_data={
            "name": "BrokenGame",
            "path": str(exe),
            "envvar": {"WINEDLLOVERRIDES": "winmm=n,b", "POLLUTED_VAR": "1"},
        },
        environment=EnvironmentPlan(
            mode=EnvironmentMode.CREATE_FROM_BUNDLE,
            prefix_name="bad-pfx",
            runner_type="wine",
            runner_name="wine-10-amd64",
            runner_installed=True,
            prefix_exists=False,
            prefix_data={"name": "bad-pfx", "type": "wine", "runner": "wine-10-amd64"},
        ),
    )

    runner_dir = config.WINE_RUNNERS_DIR / "wine-10-amd64" / "bin"
    runner_dir.mkdir(parents=True, exist_ok=True)
    (runner_dir / "wine").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    # 模拟创建 Prefix 失败
    monkeypatch.setattr(
        "services.importing.environment_executor.PrefixManager.create_prefix",
        lambda self, **kwargs: False,
    )

    q = TaskQueue()
    failed = []
    q.failed.connect(failed.append)

    err = GameImportPipeline.enqueue_import(
        q,
        cand,
        ImportOptions(auto_fetch_metadata=False, save_local_meta=False),
    )
    assert err == ""

    q.start_queue()
    assert _wait_until(lambda: len(failed) == 1)
    assert GameManager.get_game("BrokenGame") is None
    assert SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, []) == []

    # 直接调用 register_game_atomic 时若写盘失败也不应写入环境变量
    monkeypatch.setattr(
        GameManager,
        "_save_data",
        staticmethod(lambda _data: (_ for _ in ()).throw(RuntimeError("disk full"))),
    )
    with pytest.raises(RuntimeError, match="disk full"):
        GameImportPipeline.register_game_atomic(
            cand,
            ImportOptions(auto_fetch_metadata=False, save_local_meta=False),
        )
    assert SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, []) == []


def test_import_pipeline_writes_local_meta_relocatable_and_triggers_metadata(
    qapp, tmp_path, monkeypatch
):
    game_dir = tmp_path / "library" / "ATRI -My Dear Moments-"
    game_dir.mkdir(parents=True, exist_ok=True)
    exe = game_dir / "ATRI.exe"
    exe.write_bytes(b"exe")

    def _fake_get(url, timeout=15, stream=True):
        return SimpleNamespace(
            headers={"Content-Type": "image/png"},
            content=b"fake-png-data",
            raise_for_status=lambda: None,
            close=lambda: None,
        )

    monkeypatch.setattr("services.importing.asset_downloader.requests.get", _fake_get)

    cand = ImportCandidate(
        source_id="src1",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(game_dir),
        executable_path=str(exe),
        clean_name="ATRI",
        vndb_id="v27448",
        game_data={
            "name": "ATRI",
            "path": str(exe),
            "vndb": "v27448",
            "cover_source_url": "https://cdn.example.com/atri.png",
            "envvar": {"LANG": "ja_JP.UTF-8"},
        },
        environment=EnvironmentPlan(
            mode=EnvironmentMode.VIRTUAL,
            prefix_name=config.NATIVE_PREFIX_NAME,
            runner_type=config.NATIVE,
            runner_name=config.NATIVE_PREFIX_NAME,
            runner_installed=True,
            prefix_exists=True,
        ),
    )

    card = GameImportPipeline.register_game_atomic(
        cand,
        ImportOptions(auto_fetch_metadata=False, save_local_meta=True),
    )
    assert Path(card.cover_path).is_file()
    assert (game_dir / ".vnmanager" / "meta.json").is_file()
    assert [v["key"] for v in SettingsManager().get(config.USER_CONF_ENV_VARIABLE_LIST, [])] == ["LANG"]

    # 模拟整个游戏目录搬迁到新路径，LocalMetaStore 与 SinglePathScanner 应可重定位读取
    relocated_dir = tmp_path / "external_drive" / "ATRI -My Dear Moments-"
    relocated_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(game_dir), str(relocated_dir))

    meta = LocalMetaStore.load(relocated_dir)
    assert meta is not None
    assert meta["name"] == "ATRI"
    assert meta["vndb"] == "v27448"
    assert Path(meta["path"]) == (relocated_dir / "ATRI.exe").resolve()
    assert Path(meta["cover_path"]).is_file()
    assert Path(meta["cover_path"]).parent == (relocated_dir / ".vnmanager").resolve()

    scanned, scan_err = SinglePathScanner.scan(relocated_dir)
    assert scan_err == ""
    assert scanned is not None
    assert scanned.local_meta_loaded is True
    assert scanned.clean_name == "ATRI"
    assert scanned.vndb_id == "v27448"

    # 验证无封面且开启 auto_fetch_metadata 时触发 GameMetadataService.fetch_vndb
    fetched_calls = []

    class _FakeMetaService:
        def __init__(self):
            class _Sig:
                def connect(self, _fn):
                    pass

            self.metadata_updated = _Sig()

        def fetch_vndb(self, name, vndb_id, cover_path=""):
            fetched_calls.append((name, vndb_id, cover_path))

    monkeypatch.setattr(
        "services.importing.import_pipeline.GameMetadataService.get_instance",
        staticmethod(lambda: _FakeMetaService()),
    )

    game_dir2 = tmp_path / "library" / "NoCoverGame"
    game_dir2.mkdir(parents=True, exist_ok=True)
    exe2 = game_dir2 / "game.exe"
    exe2.write_bytes(b"exe")
    cand2 = ImportCandidate(
        source_id="src1",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir=str(game_dir2),
        executable_path=str(exe2),
        clean_name="NoCoverGame",
        vndb_id="v42",
        game_data={"name": "NoCoverGame", "path": str(exe2), "vndb": "v42"},
    )
    GameImportPipeline.register_game_atomic(
        cand2,
        ImportOptions(auto_fetch_metadata=True, save_local_meta=True),
    )
    assert fetched_calls == [("NoCoverGame", "v42", "")]

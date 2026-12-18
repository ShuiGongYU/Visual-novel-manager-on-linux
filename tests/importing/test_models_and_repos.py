import json

import pytest

from core import config
from core.importing.models import (
    EnvironmentMode,
    EnvironmentPlan,
    GameSource,
    ImportCandidate,
    ScanItemStatus,
    ScanResult,
    ScanResultItem,
    SourceType,
)
from core.importing.repositories import ScanResultRepository, SourceRepository


def test_models_roundtrip_and_scan_result_counts():
    source = GameSource(
        id="src-1",
        name="USB Galgames",
        path="/mnt/usb/gal",
        source_type=SourceType.LOCAL_FOLDER,
        scan_subfolders=True,
        must_contain=[".xp3"],
        should_contain=[".exe"],
        dont_scan_paths=["/mnt/usb/gal/ignore"],
        default_prefix="p1",
        auto_scan_on_start=True,
        save_local_meta=False,
        removable=True,
        last_scanned="2026-12-18 00:00:00",
    )
    restored_source = GameSource.from_dict(source.to_dict())
    assert restored_source == source

    # 显式传入空 should_contain 时应保留为空列表，不回退默认值
    empty_should = GameSource.from_dict({"id": "s2", "name": "S2", "path": "/tmp", "should_contain": []})
    assert empty_should.should_contain == []

    env = EnvironmentPlan(
        mode=EnvironmentMode.CREATE_FROM_BUNDLE,
        prefix_name="proton10",
        runner_type="proton",
        runner_name="GE-Proton10-34",
        runner_installed=True,
        prefix_exists=False,
        prefix_conflict_details=[],
        prefix_data={"name": "proton10", "type": "proton"},
    )
    candidate = ImportCandidate(
        source_id="src-1",
        source_type=SourceType.LOCAL_FOLDER,
        root_dir="/mnt/usb/gal/Clannad",
        executable_path="/mnt/usb/gal/Clannad/clannad.exe",
        candidate_executables=["/mnt/usb/gal/Clannad/clannad.exe"],
        raw_name="[汉化组] Clannad",
        clean_name="Clannad",
        vndb_id="v4",
        local_meta_loaded=True,
        game_data={"name": "Clannad"},
        environment=env,
        risk_warnings=["风险示例"],
    )
    restored_candidate = ImportCandidate.from_dict(candidate.to_dict())
    assert restored_candidate == candidate

    result = ScanResult(
        source_id="src-1",
        source_name="USB Galgames",
        scan_time="2026-12-18 01:00:00",
        items=[
            ScanResultItem(path="/a", status=ScanItemStatus.SUCCESS, game_name="A"),
            ScanResultItem(path="/b", status=ScanItemStatus.SUCCESS, game_name="B"),
            ScanResultItem(path="/c", status=ScanItemStatus.ALREADY_EXISTS, game_name="C"),
            ScanResultItem(path="/d", status=ScanItemStatus.REQUIRES_CONFIRMATION, game_name="D", related_game_name="D0"),
            ScanResultItem(path="/e", status=ScanItemStatus.SKIPPED),
            ScanResultItem(path="/f", status=ScanItemStatus.FAILED, message="err"),
        ],
    )
    restored_result = ScanResult.from_dict(result.to_dict())
    assert restored_result == result
    assert restored_result.success_count == 2
    assert restored_result.existing_count == 1
    assert restored_result.conflict_count == 1
    assert restored_result.skipped_count == 1
    assert restored_result.failed_count == 1


def test_source_repository_crud_and_dont_scan_paths(tmp_path):
    assert SourceRepository.list_sources() == []
    assert SourceRepository.get_source("missing") is None
    assert SourceRepository.delete_source("missing") is False

    src = GameSource(id="lib-1", name="中文游戏库", path=str(tmp_path / "games"))
    SourceRepository.upsert_source(src)

    raw_text = config.SOURCES_DATA.read_text(encoding="utf-8")
    assert "中文游戏库" in raw_text

    fetched = SourceRepository.get_source("lib-1")
    assert fetched is not None
    assert fetched.name == "中文游戏库"

    # 更新已有记录并添加排除路径（重复添加应去重）
    src.name = "新名称"
    SourceRepository.upsert_source(src)
    assert len(SourceRepository.list_sources()) == 1
    assert SourceRepository.get_source("lib-1").name == "新名称"

    ignore_dir = tmp_path / "games" / "subdir" / ".." / "ignore"
    assert SourceRepository.add_dont_scan_path("lib-1", str(ignore_dir)) is True
    assert SourceRepository.add_dont_scan_path("lib-1", str(tmp_path / "games" / "ignore")) is True
    assert SourceRepository.add_dont_scan_path("missing", str(tmp_path)) is False

    updated = SourceRepository.get_source("lib-1")
    assert updated.dont_scan_paths == [str((tmp_path / "games" / "ignore").resolve())]

    assert SourceRepository.delete_source("lib-1") is True
    assert SourceRepository.list_sources() == []


def test_repositories_follow_monkeypatched_config_paths_and_tolerate_corrupt_json(tmp_path, monkeypatch):
    alt_sources = tmp_path / "custom" / "sources.json"
    alt_results = tmp_path / "custom" / "scan_results.json"
    monkeypatch.setattr(config, "SOURCES_DATA", alt_sources)
    monkeypatch.setattr(config, "SCAN_RESULTS_DATA", alt_results)

    alt_sources.parent.mkdir(parents=True, exist_ok=True)
    alt_sources.write_text("{corrupt json", encoding="utf-8")
    alt_results.write_text("[]", encoding="utf-8")

    assert SourceRepository.list_sources() == []
    assert ScanResultRepository.list_results() == []

    SourceRepository.upsert_source(GameSource(id="s1", name="S1", path="/games"))
    assert alt_sources.exists()
    assert len(SourceRepository.list_sources()) == 1

    r1 = ScanResult(
        source_id="s1",
        source_name="S1",
        scan_time="2026-12-18 02:00:00",
        items=[ScanResultItem(path="/games/g1", status=ScanItemStatus.SUCCESS, game_name="G1")],
    )
    ScanResultRepository.save_result(r1)
    assert alt_results.exists()
    assert ScanResultRepository.get_result("s1").success_count == 1

    # 同 source_id 覆盖最新一次结果
    r2 = ScanResult(
        source_id="s1",
        source_name="S1",
        scan_time="2026-12-18 03:00:00",
        items=[ScanResultItem(path="/games/g2", status=ScanItemStatus.FAILED, message="boom")],
    )
    ScanResultRepository.save_result(r2)
    listed = ScanResultRepository.list_results()
    assert len(listed) == 1
    assert listed[0].failed_count == 1
    assert listed[0].success_count == 0

    assert ScanResultRepository.delete_result("s1") is True
    assert ScanResultRepository.get_result("s1") is None
    assert ScanResultRepository.delete_result("s1") is False

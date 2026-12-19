from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any, Optional

from core import config
from core.importing.models import GameSource, ScanResult, SourceType

logger = logging.getLogger(__name__)


def _read_json_dict(file_path: Path) -> dict[str, Any]:
    """安全读取 JSON 字典，文件缺失或损坏时返回空字典。"""
    if not file_path.exists():
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
        logger.warning(f"导入存储文件格式异常（预期 dict）: {file_path}")
        return {}
    except (OSError, json.JSONDecodeError) as e:
        logger.error(f"读取导入存储文件失败 {file_path}: {e}")
        return {}


def _write_json_dict(file_path: Path, data: dict[str, Any]) -> None:
    """持久化 JSON 字典。"""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def _normalize_path(path: str) -> str:
    text = str(path or "").strip()
    if not text:
        return ""
    return os.path.normpath(os.path.abspath(text))


class SourceRepository:
    """游戏导入源仓库，运行时动态读取 config.SOURCES_DATA。"""

    @staticmethod
    def _file_path() -> Path:
        return Path(config.SOURCES_DATA)

    @staticmethod
    def list_sources() -> list[GameSource]:
        raw = _read_json_dict(SourceRepository._file_path())
        sources: list[GameSource] = []
        for source_id, payload in raw.items():
            if not isinstance(payload, dict):
                continue
            item = dict(payload)
            item.setdefault("id", str(source_id))
            try:
                sources.append(GameSource.from_dict(item))
            except ValueError as e:
                logger.warning(f"跳过无效导入源记录 '{source_id}': {e}")
        return sources

    @staticmethod
    def get_source(source_id: str) -> Optional[GameSource]:
        if not source_id:
            return None
        raw = _read_json_dict(SourceRepository._file_path())
        payload = raw.get(source_id)
        if not isinstance(payload, dict):
            return None
        item = dict(payload)
        item.setdefault("id", source_id)
        return GameSource.from_dict(item)

    @staticmethod
    def upsert_source(source: GameSource) -> GameSource:
        if not source.id:
            raise ValueError("GameSource.id 不能为空")
        raw = _read_json_dict(SourceRepository._file_path())
        raw[source.id] = source.to_dict()
        _write_json_dict(SourceRepository._file_path(), raw)
        return source

    @staticmethod
    def delete_source(source_id: str) -> bool:
        if not source_id:
            return False
        raw = _read_json_dict(SourceRepository._file_path())
        if source_id not in raw:
            return False
        del raw[source_id]
        _write_json_dict(SourceRepository._file_path(), raw)
        return True

    @staticmethod
    def add_dont_scan_path(source_id: str, path: str) -> bool:
        normalized = _normalize_path(path)
        if not normalized:
            return False
        source = SourceRepository.get_source(source_id)
        if source is None:
            return False
        existing_normalized = {_normalize_path(p) for p in source.dont_scan_paths}
        if normalized not in existing_normalized:
            source.dont_scan_paths.append(normalized)
            SourceRepository.upsert_source(source)
        return True

    @staticmethod
    def find_by_path(path: str) -> Optional[GameSource]:
        norm = _normalize_path(path)
        if not norm:
            return None
        for src in SourceRepository.list_sources():
            if _normalize_path(src.path) == norm:
                return src
        return None

    @staticmethod
    def ensure_local_folder(
        path: str,
        *,
        name: str = "",
        default_prefix: str = "",
        scan_subfolders: bool = True,
        auto_scan_on_start: bool = False,
        save_local_meta: bool = True,
        removable: bool = False,
    ) -> tuple[GameSource, bool]:
        """按规范化路径查找或创建本地文件夹导入源，返回 (source, created)。"""
        norm = _normalize_path(path)
        if not norm:
            raise ValueError("Source path cannot be empty")
        existing = SourceRepository.list_sources()
        for src in existing:
            if _normalize_path(src.path) == norm:
                return src, False

        existing_ids = {src.id for src in existing}
        while True:
            candidate_id = f"src-{uuid.uuid4().hex[:10]}"
            if candidate_id not in existing_ids:
                break

        clean_name = str(name or "").strip() or Path(norm).name or norm
        source = GameSource(
            id=candidate_id,
            name=clean_name,
            path=norm,
            source_type=SourceType.LOCAL_FOLDER,
            scan_subfolders=bool(scan_subfolders),
            default_prefix=str(default_prefix or "").strip(),
            auto_scan_on_start=bool(auto_scan_on_start),
            save_local_meta=bool(save_local_meta),
            removable=bool(removable),
        )
        SourceRepository.upsert_source(source)
        return source, True


class ScanResultRepository:
    """导入源扫描结果仓库，运行时动态读取 config.SCAN_RESULTS_DATA。"""

    @staticmethod
    def _file_path() -> Path:
        return Path(config.SCAN_RESULTS_DATA)

    @staticmethod
    def save_result(result: ScanResult) -> ScanResult:
        if not result.source_id:
            raise ValueError("ScanResult.source_id 不能为空")
        raw = _read_json_dict(ScanResultRepository._file_path())
        raw[result.source_id] = result.to_dict()
        _write_json_dict(ScanResultRepository._file_path(), raw)
        return result

    @staticmethod
    def get_result(source_id: str) -> Optional[ScanResult]:
        if not source_id:
            return None
        raw = _read_json_dict(ScanResultRepository._file_path())
        payload = raw.get(source_id)
        if not isinstance(payload, dict):
            return None
        item = dict(payload)
        item.setdefault("source_id", source_id)
        return ScanResult.from_dict(item)

    @staticmethod
    def list_results() -> list[ScanResult]:
        raw = _read_json_dict(ScanResultRepository._file_path())
        results: list[ScanResult] = []
        for source_id, payload in raw.items():
            if not isinstance(payload, dict):
                continue
            item = dict(payload)
            item.setdefault("source_id", str(source_id))
            try:
                results.append(ScanResult.from_dict(item))
            except ValueError as e:
                logger.warning(f"跳过无效扫描结果 '{source_id}': {e}")
        return results

    @staticmethod
    def delete_result(source_id: str) -> bool:
        if not source_id:
            return False
        raw = _read_json_dict(ScanResultRepository._file_path())
        if source_id not in raw:
            return False
        del raw[source_id]
        _write_json_dict(ScanResultRepository._file_path(), raw)
        return True


def resolve_source_id(card_path: str, sources: list[GameSource]) -> str:
    """规范化路径后对常驻目录做最长前缀匹配，匹配不到返回空串。"""
    card_norm = _normalize_path(card_path)
    if not card_norm or not sources:
        return ""

    best_id = ""
    best_len = -1
    for source in sources:
        if not source or not source.id or not source.path:
            continue
        src_norm = _normalize_path(source.path)
        if not src_norm:
            continue
        try:
            if os.path.commonpath([card_norm, src_norm]) != src_norm:
                continue
        except ValueError:
            continue
        if len(src_norm) > best_len:
            best_len = len(src_norm)
            best_id = source.id
    return best_id


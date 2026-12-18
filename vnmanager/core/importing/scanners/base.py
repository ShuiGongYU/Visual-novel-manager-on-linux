from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from core.importing.executable_detector import ExecutableDetector
from core.importing.local_meta import LocalMetaStore
from core.importing.models import EnvironmentMode, EnvironmentPlan, ImportCandidate
from core.importing.name_extractor import NameExtractor
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface


def normalize_path(path: str | Path) -> str:
    """将路径规范化为可稳定比较的绝对路径字符串。"""
    text = os.fspath(path)
    if not text:
        return ""
    try:
        return str(Path(text).resolve())
    except OSError:
        return os.path.normpath(os.path.abspath(text))


def build_reuse_environment_plan(prefix_name: str) -> Optional[EnvironmentPlan]:
    """根据已有 Prefix 名称构造复用的环境规划对象。"""
    clean_prefix = str(prefix_name or "").strip()
    if not clean_prefix:
        return None

    info = PrefixManager.resolve_prefix_info(clean_prefix)
    is_virtual = PrefixManager.is_virtual_prefix_name(clean_prefix)
    if is_virtual:
        is_available = isinstance(info, dict)
        return EnvironmentPlan(
            mode=EnvironmentMode.VIRTUAL,
            prefix_name=clean_prefix,
            runner_type=str(info.get("type", "")) if is_available else "",
            runner_name=clean_prefix,
            runner_installed=is_available,
            prefix_exists=is_available,
            prefix_conflict_details=[],
            prefix_data=dict(info) if is_available else {},
        )

    prefix_exists = isinstance(info, dict)
    runner_path = str(info.get("runner", "") or "") if prefix_exists else ""
    runner_name = Path(runner_path).name if runner_path else ""
    runner_installed = RunnerManagerInterface.is_runner_valid(runner_path) if runner_path else False
    return EnvironmentPlan(
        mode=EnvironmentMode.REUSE_EXISTING,
        prefix_name=clean_prefix,
        runner_type=str(info.get("type", "")) if prefix_exists else "",
        runner_name=runner_name,
        runner_installed=runner_installed,
        prefix_exists=prefix_exists,
        prefix_conflict_details=[],
        prefix_data=dict(info) if prefix_exists else {},
    )


def build_directory_candidate(
    root_dir: Path,
    source_id: str,
    source_type: str,
    forced_exe: str = "",
    default_prefix: str = "",
) -> ImportCandidate:
    """结合本地元信息、可执行程序探测与标题清洗生成候选项。"""
    resolved_root = Path(normalize_path(root_dir))
    local_meta = LocalMetaStore.load(resolved_root)
    best_exe, detected = ExecutableDetector.detect(resolved_root)

    executable_path = ""
    if forced_exe:
        executable_path = normalize_path(forced_exe)
    elif local_meta and local_meta.get("path"):
        executable_path = str(local_meta["path"])
    else:
        executable_path = best_exe

    candidates: list[str] = []
    if executable_path:
        candidates.append(executable_path)
    for item in detected:
        if item not in candidates:
            candidates.append(item)

    raw_name = resolved_root.name or (Path(executable_path).stem if executable_path else "")
    if local_meta and local_meta.get("name"):
        clean_name = str(local_meta["name"])
    else:
        clean_name = NameExtractor.extract(raw_name)

    vndb_id = str(local_meta.get("vndb", "")) if local_meta else ""
    game_data: dict[str, Any]
    if local_meta:
        game_data = dict(local_meta)
        game_data["name"] = clean_name
        game_data["path"] = executable_path
    else:
        game_data = {
            "name": clean_name,
            "path": executable_path,
        }

    environment = build_reuse_environment_plan(default_prefix) if default_prefix else None

    return ImportCandidate(
        source_id=source_id,
        source_type=source_type,
        root_dir=str(resolved_root),
        executable_path=executable_path,
        candidate_executables=candidates,
        raw_name=raw_name,
        clean_name=clean_name,
        vndb_id=vndb_id,
        local_meta_loaded=local_meta is not None,
        game_data=game_data,
        environment=environment,
        risk_warnings=[],
    )

from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.importing.models import ImportCandidate, SourceType
from core.importing.scanners.base import build_directory_candidate


class SinglePathScanner:
    """从单个可执行文件或单个游戏目录生成导入候选项。"""

    @staticmethod
    def scan(path: str | Path, default_prefix: str = "") -> tuple[Optional[ImportCandidate], str]:
        target = Path(path)
        if not target.exists():
            return (None, f"路径不存在: {target}")

        if target.is_file():
            candidate = build_directory_candidate(
                root_dir=target.parent,
                source_id=SourceType.SINGLE_PATH,
                source_type=SourceType.SINGLE_PATH,
                forced_exe=str(target),
                default_prefix=default_prefix,
            )
            return (candidate, "")

        if target.is_dir():
            candidate = build_directory_candidate(
                root_dir=target,
                source_id=SourceType.SINGLE_PATH,
                source_type=SourceType.SINGLE_PATH,
                default_prefix=default_prefix,
            )
            if not candidate.executable_path:
                return (None, f"目录中未找到可执行程序: {target}")
            return (candidate, "")

        return (None, f"不支持的路径类型: {target}")

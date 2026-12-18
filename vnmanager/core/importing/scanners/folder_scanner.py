from __future__ import annotations

import fnmatch
import logging
import os
from collections import deque
from pathlib import Path

from core.importing.executable_detector import EXECUTABLE_EXTENSIONS, ExecutableDetector
from core.importing.models import GameSource, ImportCandidate, ScanItemStatus, ScanResultItem
from core.importing.scanners.base import build_directory_candidate, normalize_path

logger = logging.getLogger(__name__)

_GLOB_CHARS = ("*", "?", "[")


def _entry_matches(entry_name: str, is_file: bool, pattern: str, ignore_blacklisted_exe: bool = False) -> bool:
    pat = str(pattern or "").strip()
    if not pat:
        return False

    pat_lower = pat.lower()
    name_lower = entry_name.lower()

    if pat_lower.startswith("."):
        if not is_file or not name_lower.endswith(pat_lower):
            return False
        if ignore_blacklisted_exe and pat_lower in EXECUTABLE_EXTENSIONS and ExecutableDetector.is_blacklisted(entry_name):
            return False
        return True

    if any(ch in pat_lower for ch in _GLOB_CHARS):
        return fnmatch.fnmatch(name_lower, pat_lower)

    return name_lower == pat_lower


class LocalFolderScanner:
    """广度优先扫描本地游戏库目录并产出待导入候选项。"""

    @staticmethod
    def _matches_game_root(dir_entries: list[tuple[str, bool]], source: GameSource) -> bool:
        if not source.must_contain and not source.should_contain:
            return False

        if source.must_contain:
            must_ok = all(
                any(_entry_matches(name, is_file, pat, ignore_blacklisted_exe=False) for name, is_file in dir_entries)
                for pat in source.must_contain
            )
            if not must_ok:
                return False

        if source.should_contain:
            return any(
                _entry_matches(name, is_file, pat, ignore_blacklisted_exe=True)
                for pat in source.should_contain
                for name, is_file in dir_entries
            )

        return True

    @staticmethod
    def scan_with_issues(
        source: GameSource,
        sub_source_paths: set[str] | None = None,
    ) -> tuple[list[ImportCandidate], list[ScanResultItem]]:
        issues: list[ScanResultItem] = []
        candidates: list[ImportCandidate] = []

        root = Path(source.path)
        if not source.path or not root.exists() or not root.is_dir():
            msg = f"导入源路径不存在或未挂载: {source.path}"
            logger.warning(msg)
            issues.append(
                ScanResultItem(
                    path=source.path,
                    status=ScanItemStatus.FAILED,
                    message=msg,
                )
            )
            return (candidates, issues)

        excluded = {normalize_path(p) for p in source.dont_scan_paths if str(p).strip()}
        if sub_source_paths:
            excluded.update(normalize_path(p) for p in sub_source_paths if str(p).strip())

        visited: set[str] = set()
        queue: deque[tuple[Path, int]] = deque([(root, 0)])

        while queue:
            current_dir, depth = queue.popleft()
            norm_current = normalize_path(current_dir)
            if not norm_current or norm_current in visited or norm_current in excluded:
                continue
            visited.add(norm_current)

            try:
                names = sorted(os.listdir(current_dir), key=str.lower)
            except OSError as e:
                logger.warning(f"无法读取目录 {current_dir}: {e}")
                issues.append(
                    ScanResultItem(
                        path=str(current_dir),
                        status=ScanItemStatus.FAILED,
                        message=f"读取目录失败: {e}",
                    )
                )
                continue

            dir_entries: list[tuple[str, bool]] = []
            subdirs: list[Path] = []
            for name in names:
                if name in {".vnmanager", ".lvnm"}:
                    continue
                entry_path = current_dir / name
                try:
                    is_dir = entry_path.is_dir()
                    is_file = entry_path.is_file()
                except OSError:
                    continue
                dir_entries.append((name, is_file))
                if is_dir:
                    subdirs.append(entry_path)

            if LocalFolderScanner._matches_game_root(dir_entries, source):
                candidate = build_directory_candidate(
                    root_dir=current_dir,
                    source_id=source.id,
                    source_type=source.source_type,
                    default_prefix=source.default_prefix,
                )
                candidates.append(candidate)
                # 认定为游戏根目录后不再深入其子目录
                continue

            if source.scan_subfolders or depth == 0:
                for subdir in subdirs:
                    norm_sub = normalize_path(subdir)
                    if norm_sub and norm_sub not in visited and norm_sub not in excluded:
                        queue.append((subdir, depth + 1))

        return (candidates, issues)

    @staticmethod
    def scan(source: GameSource, sub_source_paths: set[str] | None = None) -> list[ImportCandidate]:
        candidates, _ = LocalFolderScanner.scan_with_issues(source, sub_source_paths=sub_source_paths)
        return candidates

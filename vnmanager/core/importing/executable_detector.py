from __future__ import annotations

import logging
import os
from difflib import SequenceMatcher
from pathlib import Path

from core.fs_utils import has_real_permissions
from core.importing.name_extractor import NameExtractor

logger = logging.getLogger(__name__)

EXECUTABLE_EXTENSIONS = frozenset({".exe", ".sh", ".appimage"})

BLACKLIST_PREFIXES = (
    "unins",
    "uninstall",
    "setup",
    "install",
    "config",
    "setting",
    "crash",
    "report",
    "dxsetup",
    "vcredist",
    "directx",
    "updater",
    "launcher_update",
)

BLACKLIST_SUBSTRINGS = (
    "インストール",
    "チェッカ",
    "セットアップ",
    "コンフィグ",
    "エンジン設定",
    "環境設定",
    "卸载",
    "安装程序",
    "环境设置",
    "引擎设置",
)

_REASONABLE_MAX_SIZE = 500 * 1024 * 1024
_SIZE_CAP_FOR_TIEBREAK = 50 * 1024 * 1024


class ExecutableDetector:
    """扫描游戏目录并评分选出最可能的主可执行程序。"""

    @staticmethod
    def is_blacklisted(path: str | Path) -> bool:
        stem = Path(path).stem.lower()
        return stem.startswith(BLACKLIST_PREFIXES) or any(
            keyword in stem for keyword in BLACKLIST_SUBSTRINGS
        )

    @staticmethod
    def _is_executable_candidate(path: Path, allow_header_probe: bool = True) -> bool:
        try:
            if not path.is_file():
                return False
        except OSError:
            return False

        if path.suffix.lower() in EXECUTABLE_EXTENSIONS:
            return True

        if not allow_header_probe:
            return False

        # 仅在具有执行权限且文件头为 ELF 或 shebang 脚本时纳入，避免 FAT32/NTFS 下全文件误判
        try:
            if os.access(path, os.X_OK):
                with open(path, "rb") as f:
                    header = f.read(4)
                return header.startswith(b"\x7fELF") or header.startswith(b"#!")
        except OSError:
            return False
        return False

    @staticmethod
    def _score_candidate(path: Path, is_top_level: bool, raw_dir_name: str, clean_dir_name: str) -> tuple[float, str]:
        not_blacklisted = 0.0 if ExecutableDetector.is_blacklisted(path) else 100.0
        top_score = 20.0 if is_top_level else 0.0

        stem_lower = path.stem.lower()
        sim_raw = SequenceMatcher(None, raw_dir_name.lower(), stem_lower).ratio() if raw_dir_name else 0.0
        sim_clean = SequenceMatcher(None, clean_dir_name.lower(), stem_lower).ratio() if clean_dir_name else 0.0
        similarity = max(sim_raw, sim_clean) * 10.0

        size_score = 0.0
        try:
            size = path.stat().st_size
            if 0 < size <= _REASONABLE_MAX_SIZE:
                size_score = 1.0 + (min(size, _SIZE_CAP_FOR_TIEBREAK) / _SIZE_CAP_FOR_TIEBREAK) * 0.5
            elif size > _REASONABLE_MAX_SIZE:
                size_score = 0.5
        except OSError:
            size_score = 0.0

        total = not_blacklisted + top_score + similarity + size_score
        # 同分时按路径字典序稳定排序
        return (total, path.name.lower())

    @staticmethod
    def detect(root_dir: str | Path) -> tuple[str, list[str]]:
        root = Path(root_dir)
        if not root.exists() or not root.is_dir():
            return ("", [])

        candidates: list[tuple[Path, bool]] = []
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError as e:
            logger.warning(f"无法读取目录 {root}: {e}")
            return ("", [])

        allow_top_header_probe = has_real_permissions(root)
        subdirs: list[Path] = []
        for entry in entries:
            if entry.name in {".vnmanager", ".lvnm"}:
                continue
            try:
                if entry.is_dir():
                    subdirs.append(entry)
                elif ExecutableDetector._is_executable_candidate(
                    entry,
                    allow_header_probe=allow_top_header_probe,
                ):
                    candidates.append((entry, True))
            except OSError:
                continue

        for subdir in subdirs:
            try:
                sub_entries = sorted(subdir.iterdir(), key=lambda p: p.name.lower())
            except OSError as e:
                logger.warning(f"无法读取子目录 {subdir}: {e}")
                continue
            for sub_entry in sub_entries:
                if sub_entry.name in {".vnmanager", ".lvnm"}:
                    continue
                if ExecutableDetector._is_executable_candidate(
                    sub_entry,
                    allow_header_probe=False,
                ):
                    candidates.append((sub_entry, False))

        if not candidates:
            return ("", [])

        raw_dir_name = root.name
        clean_dir_name = NameExtractor.extract(raw_dir_name)

        scored = sorted(
            candidates,
            key=lambda item: (
                -ExecutableDetector._score_candidate(item[0], item[1], raw_dir_name, clean_dir_name)[0],
                item[0].name.lower(),
                str(item[0]),
            ),
        )
        sorted_paths = [str(item[0].resolve()) for item in scored]
        return (sorted_paths[0], sorted_paths)

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Optional


class SourceType(StrEnum):
    """游戏导入源类型。"""

    LOCAL_FOLDER = "local_folder"
    SINGLE_PATH = "single_path"
    CONFIG_BUNDLE = "config_bundle"


class EnvironmentMode(StrEnum):
    """导入候选游戏的运行环境规划模式。"""

    REUSE_EXISTING = "reuse_existing"
    CREATE_FROM_BUNDLE = "create_from_bundle"
    VIRTUAL = "virtual"


class ScanItemStatus(StrEnum):
    """扫描结果单项状态。"""

    SUCCESS = "success"
    ALREADY_EXISTS = "already_exists"
    REQUIRES_CONFIRMATION = "requires_confirmation"
    SKIPPED = "skipped"
    FAILED = "failed"


def _default_should_contain() -> list[str]:
    return [".exe", ".sh", ".appimage"]


def _str_list(value: Any, default: Optional[list[str]] = None) -> list[str]:
    if value is None:
        return list(default) if default is not None else []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item)]
    return list(default) if default is not None else []


@dataclass
class GameSource:
    """本地游戏库或导入源配置。"""

    id: str
    name: str
    path: str
    source_type: str = SourceType.LOCAL_FOLDER
    scan_subfolders: bool = True
    must_contain: list[str] = field(default_factory=list)
    should_contain: list[str] = field(default_factory=_default_should_contain)
    dont_scan_paths: list[str] = field(default_factory=list)
    default_prefix: str = ""
    auto_scan_on_start: bool = False
    save_local_meta: bool = True
    removable: bool = False
    last_scanned: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_type"] = str(self.source_type)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GameSource:
        if not isinstance(data, dict):
            raise ValueError("GameSource 数据必须为字典")
        source_type = str(data.get("source_type") or SourceType.LOCAL_FOLDER)
        should_raw = data.get("should_contain")
        should_contain = (
            _default_should_contain()
            if should_raw is None
            else [str(item) for item in should_raw if str(item)]
            if isinstance(should_raw, (list, tuple))
            else _default_should_contain()
        )
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            path=str(data.get("path", "")),
            source_type=source_type,
            scan_subfolders=bool(data.get("scan_subfolders", True)),
            must_contain=_str_list(data.get("must_contain")),
            should_contain=should_contain,
            dont_scan_paths=_str_list(data.get("dont_scan_paths")),
            default_prefix=str(data.get("default_prefix", "")),
            auto_scan_on_start=bool(data.get("auto_scan_on_start", False)),
            save_local_meta=bool(data.get("save_local_meta", True)),
            removable=bool(data.get("removable", False)),
            last_scanned=str(data.get("last_scanned", "")),
        )


@dataclass
class EnvironmentPlan:
    """游戏导入前的 Prefix/Runner 预检与规划结果。"""

    mode: str
    prefix_name: str
    runner_type: str = ""
    runner_name: str = ""
    runner_installed: bool = False
    prefix_exists: bool = False
    prefix_conflict_details: list[str] = field(default_factory=list)
    prefix_data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["mode"] = str(self.mode)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EnvironmentPlan:
        if not isinstance(data, dict):
            raise ValueError("EnvironmentPlan 数据必须为字典")
        prefix_data = data.get("prefix_data")
        return cls(
            mode=str(data.get("mode", EnvironmentMode.REUSE_EXISTING)),
            prefix_name=str(data.get("prefix_name", "")),
            runner_type=str(data.get("runner_type", "")),
            runner_name=str(data.get("runner_name", "")),
            runner_installed=bool(data.get("runner_installed", False)),
            prefix_exists=bool(data.get("prefix_exists", False)),
            prefix_conflict_details=_str_list(data.get("prefix_conflict_details")),
            prefix_data=dict(prefix_data) if isinstance(prefix_data, dict) else {},
        )


@dataclass
class ImportCandidate:
    """扫描或解析产出的待确认导入候选项。"""

    source_id: str
    source_type: str
    root_dir: str
    executable_path: str
    candidate_executables: list[str] = field(default_factory=list)
    raw_name: str = ""
    clean_name: str = ""
    vndb_id: str = ""
    local_meta_loaded: bool = False
    game_data: dict[str, Any] = field(default_factory=dict)
    environment: Optional[EnvironmentPlan] = None
    risk_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_type"] = str(self.source_type)
        data["environment"] = self.environment.to_dict() if self.environment is not None else None
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ImportCandidate:
        if not isinstance(data, dict):
            raise ValueError("ImportCandidate 数据必须为字典")
        env_raw = data.get("environment")
        env = EnvironmentPlan.from_dict(env_raw) if isinstance(env_raw, dict) else None
        game_data_raw = data.get("game_data")
        return cls(
            source_id=str(data.get("source_id", "")),
            source_type=str(data.get("source_type", SourceType.LOCAL_FOLDER)),
            root_dir=str(data.get("root_dir", "")),
            executable_path=str(data.get("executable_path", "")),
            candidate_executables=_str_list(data.get("candidate_executables")),
            raw_name=str(data.get("raw_name", "")),
            clean_name=str(data.get("clean_name", "")),
            vndb_id=str(data.get("vndb_id", "")),
            local_meta_loaded=bool(data.get("local_meta_loaded", False)),
            game_data=dict(game_data_raw) if isinstance(game_data_raw, dict) else {},
            environment=env,
            risk_warnings=_str_list(data.get("risk_warnings")),
        )


@dataclass
class ScanResultItem:
    """单条扫描处理记录。"""

    path: str
    status: str
    game_name: str = ""
    related_game_name: str = ""
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = str(self.status)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScanResultItem:
        if not isinstance(data, dict):
            raise ValueError("ScanResultItem 数据必须为字典")
        return cls(
            path=str(data.get("path", "")),
            status=str(data.get("status", ScanItemStatus.FAILED)),
            game_name=str(data.get("game_name", "")),
            related_game_name=str(data.get("related_game_name", "")),
            message=str(data.get("message", "")),
        )


@dataclass
class ScanResult:
    """单个导入源的最新一次扫描汇总。"""

    source_id: str
    source_name: str
    scan_time: str = ""
    items: list[ScanResultItem] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return sum(1 for item in self.items if item.status == ScanItemStatus.SUCCESS)

    @property
    def conflict_count(self) -> int:
        return sum(1 for item in self.items if item.status == ScanItemStatus.REQUIRES_CONFIRMATION)

    @property
    def failed_count(self) -> int:
        return sum(1 for item in self.items if item.status == ScanItemStatus.FAILED)

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.items if item.status == ScanItemStatus.SKIPPED)

    @property
    def existing_count(self) -> int:
        return sum(1 for item in self.items if item.status == ScanItemStatus.ALREADY_EXISTS)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "source_name": self.source_name,
            "scan_time": self.scan_time,
            "items": [item.to_dict() for item in self.items],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScanResult:
        if not isinstance(data, dict):
            raise ValueError("ScanResult 数据必须为字典")
        raw_items = data.get("items")
        items = (
            [ScanResultItem.from_dict(item) for item in raw_items if isinstance(item, dict)]
            if isinstance(raw_items, list)
            else []
        )
        return cls(
            source_id=str(data.get("source_id", "")),
            source_name=str(data.get("source_name", "")),
            scan_time=str(data.get("scan_time", "")),
            items=items,
        )

from __future__ import annotations

import json
from core import config
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field, fields, asdict
from typing import Any, Dict, Optional

VALID_STATUSES = ("not_started", "playing", "completed", "on_hold")


def normalize_str_list(raw: Any) -> list[str]:
    """清洗字符串列表：转字符串、去首尾空白、去空项、保序去重。"""
    if raw is None:
        return []
    items = [raw] if isinstance(raw, str) else list(raw) if isinstance(raw, (list, tuple, set)) else []
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        clean = str(item or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            result.append(clean)
    return result

@dataclass
class GameScope:
    enabled: str = "false"
    parameters: str = ""

@dataclass
class RtUpscaler:
    enabled: str = "false"
    parameters: str = ""

@dataclass
class Pc98Settings:
    model: str = ""
    base_clock: str = ""
    cpu_multiplier: str = ""
    ram_size: str = ""
    sound_board: str = ""
    gdc: str = ""

@dataclass
class SavedataFolder:
    path: str = ""
    excluded: list[str] = field(default_factory=list)
    source_id: str = "primary"

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            path=str(data.get("path", "")),
            excluded=[str(path) for path in data.get("excluded", [])],
            source_id=str(data.get("source_id", "primary")),
        )

@dataclass
class SavedataFileGroup:
    root: str = ""
    files: list[str] = field(default_factory=list)
    source_id: str = "primary"

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            root=str(data.get("root", "")),
            files=[str(path) for path in data.get("files", [])],
            source_id=str(data.get("source_id", "primary")),
        )

@dataclass
class SavedataConfig:
    version: int = 1
    mode: str = "folders"
    folders: list[SavedataFolder] = field(default_factory=list)
    file_groups: list[SavedataFileGroup] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict | None, legacy_path: str = ""):
        if not data:
            folders = [SavedataFolder(path=legacy_path)] if legacy_path else []
            return cls(folders=folders)

        mode = str(data.get("mode", "folders"))
        return cls(
            version=int(data.get("version", 1)),
            mode=mode if mode in {"folders", "files"} else "folders",
            folders=[SavedataFolder.from_dict(item) for item in data.get("folders", [])],
            file_groups=[SavedataFileGroup.from_dict(item) for item in data.get("file_groups", [])],
        )

    def primary_path(self) -> str:
        if self.mode == "files":
            return self.file_groups[0].root if self.file_groups else ""
        return self.folders[0].path if self.folders else ""

@dataclass
class GameCard:
    name: str
    path: str
    prefix: str
    vndb: str
    bangumi: str = ""
    ymgal: str = ""
    umu_gameid: str = "umu-default"
    umu_store: str = "none"
    cover_path: str = ""
    layout_path: str = ""
    cover_source_url: str = ""
    layout_source_url: str = ""
    last_played: str = ""
    ogtitle: str = ""
    manual_name: Optional[bool] = None
    envvar: Dict[str, str] = field(default_factory=dict)
    dlloverride: Dict[str, str] = field(default_factory=dict)
    gamescope: GameScope = field(default_factory=GameScope)
    rtUpscaler: RtUpscaler = field(default_factory=RtUpscaler)
    pc98: Pc98Settings = field(default_factory=Pc98Settings)
    update_date: str = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
    status: str = "not_started"
    tags: list[str] = field(default_factory=list)
    developers: list[str] = field(default_factory=list)
    detail_id: str = ""
    my_rating: int = 0
    comment: str = ""
    private_comment: bool = False
    notes: list[Dict[str, str]] = field(default_factory=list)
    public_note_id: str = ""
    meta_locks: Dict[str, Any] = field(default_factory=dict)
    meta_field_sources: Dict[str, str] = field(default_factory=dict)
    meta_locked_sources: list[str] = field(default_factory=list)
    pre_launch_args: str = ""
    disable_network: bool = False
    timetracker_autostart: bool | None = None
    pre_launch_script: str = ""
    pre_launch_script_wait: bool = False
    exit_script: str = ""
    registry_path: str = ""
    arguments: str = ""
    savedata_path: str = ""
    savedata: SavedataConfig = field(default_factory=SavedataConfig)
    gdrive: bool = False

    def __post_init__(self) -> None:
        self.vndb = str(self.vndb or "").strip()
        self.bangumi = str(self.bangumi or "").strip()
        self.ymgal = str(self.ymgal or "").strip()
        if self.status not in VALID_STATUSES:
            self.status = "not_started"
        self.tags = normalize_str_list(self.tags)
        self.developers = normalize_str_list(self.developers)
        self.detail_id = str(self.detail_id or "").strip()
        self.comment = str(self.comment or "")
        self.private_comment = self.private_comment is True
        if not isinstance(self.manual_name, bool):
            self.manual_name = None
        try:
            self.my_rating = min(10, max(0, int(self.my_rating or 0)))
        except (TypeError, ValueError, OverflowError):
            self.my_rating = 0

        from core.model.game_notes import sync_notes_and_comment

        self.notes, self.public_note_id, self.comment = sync_notes_and_comment(
            self.notes,
            self.public_note_id,
            self.comment,
            legacy_key=self.name,
            prefer_comment=False,
        )

        from core.metadata.user_overrides import (
            normalize_meta_field_sources,
            normalize_meta_locked_sources,
            normalize_meta_locks,
        )

        self.meta_locks = normalize_meta_locks(self.meta_locks)
        self.meta_field_sources = normalize_meta_field_sources(self.meta_field_sources)
        self.meta_locked_sources = normalize_meta_locked_sources(self.meta_locked_sources)

    @classmethod
    def from_dict(cls, name: str, data: dict):
        temp_data = data.copy()

        gs_data = temp_data.pop("gamescope", {})
        gs = GameScope(**gs_data)

        upsaler_data = temp_data.pop("rtUpscaler", {})
        upscaler = RtUpscaler(**upsaler_data)

        pc98_data = temp_data.pop("pc98", {})
        pc98 = Pc98Settings(**{key: value for key, value in pc98_data.items() if key in {item.name for item in fields(Pc98Settings)}})

        legacy_savedata_path = str(temp_data.get("savedata_path", ""))
        savedata = SavedataConfig.from_dict(temp_data.pop("savedata", None), legacy_savedata_path)

        temp_data["umu_gameid"] = temp_data.pop("umu-gameid", "umu-default")
        temp_data["umu_store"] = temp_data.pop("umu-store", "none")

        # 旧数据迁移：label -> tags；缺失 status 时按 last_played 推断，非法状态回落默认
        legacy_label = str(temp_data.pop("label", "") or "").strip()
        raw_tags = normalize_str_list(temp_data.get("tags"))
        if not raw_tags and legacy_label:
            raw_tags = [legacy_label]
        temp_data["tags"] = raw_tags

        temp_data["developers"] = normalize_str_list(temp_data.get("developers"))
        temp_data["bangumi"] = str(temp_data.get("bangumi") or "")
        temp_data["ymgal"] = str(temp_data.get("ymgal") or "")

        raw_status = temp_data.get("status")
        last_played_val = str(temp_data.get("last_played") or "").strip()
        if "status" not in data or raw_status is None or raw_status == "":
            temp_data["status"] = "playing" if last_played_val else "not_started"
        else:
            status_str = str(raw_status)
            temp_data["status"] = status_str if status_str in VALID_STATUSES else "not_started"

        if "name" in temp_data:
            temp_data.pop("name")

        # Drop unused keys to avoid error
        valid_fields = {f.name for f in fields(cls)}
        temp_data = {k: v for k, v in temp_data.items() if k in valid_fields}

        card = cls(name=name, gamescope=gs, rtUpscaler=upscaler, pc98=pc98, savedata=savedata, **temp_data)
        card.savedata_path = savedata.primary_path() or legacy_savedata_path
        return card

    def to_dict(self):
        # Keep the legacy field synchronized during the schema transition.
        if not self.savedata.folders and not self.savedata.file_groups and self.savedata_path:
            self.savedata = SavedataConfig.from_dict(None, self.savedata_path)
        self.savedata_path = self.savedata.primary_path()
        data = asdict(self)
        
        data["umu-gameid"] = data.pop("umu_gameid")
        data["umu-store"] = data.pop("umu_store")
        return data

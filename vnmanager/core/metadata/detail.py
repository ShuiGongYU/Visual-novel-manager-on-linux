from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, TypeVar

# VNDB 图片评分范围 0-2，达到该值视为敏感
SENSITIVE_IMAGE_THRESHOLD = 1.0

_T = TypeVar("_T")


def _build(cls: type[_T], raw: Any) -> _T | None:
    """忽略未知键构造数据类，类型不符时返回 None。"""
    if not isinstance(raw, dict):
        return None
    known = {f.name for f in fields(cls)}
    try:
        return cls(**{k: v for k, v in raw.items() if k in known})
    except TypeError:
        return None


def _build_list(cls: type[_T], raw: Any) -> list[_T]:
    if not isinstance(raw, list):
        return []
    return [item for item in (_build(cls, entry) for entry in raw) if item is not None]


@dataclass
class DetailImage:
    """远端图片及其敏感标记，local_path 为空表示尚未缓存。"""

    url: str = ""
    thumbnail_url: str = ""
    local_path: str = ""
    sensitive: bool = False


@dataclass
class DetailTag:
    """数据源标签，name 保留原文以便按界面语言翻译。"""

    name: str = ""
    spoiler: int = 0
    sensitive: bool = False
    category: str = ""
    rating: float = 0.0


@dataclass
class CharacterInfo:
    source: str = ""
    id: str = ""
    name: str = ""
    original_name: str = ""
    role: str = ""
    voice_actors: list[str] = field(default_factory=list)
    description: str = ""
    birthday: str = ""
    blood_type: str = ""
    height: int = 0
    weight: int = 0
    measurements: str = ""
    image: DetailImage = field(default_factory=DetailImage)

    def __post_init__(self) -> None:
        if isinstance(self.image, dict):
            self.image = _build(DetailImage, self.image) or DetailImage()


@dataclass
class StaffInfo:
    source: str = ""
    id: str = ""
    name: str = ""
    original_name: str = ""
    role: str = ""
    note: str = ""


@dataclass
class GameDetail:
    """单个游戏抓取到的完整资料，与 GameCard 分开存储。"""

    descriptions: dict[str, str] = field(default_factory=dict)
    ratings: dict[str, float] = field(default_factory=dict)
    release_date: str = ""
    release_date_source: str = ""
    length: int = 0
    length_minutes: int = 0
    engine: str = ""
    steam_id: str = ""
    tags: list[DetailTag] = field(default_factory=list)
    tags_source: str = ""
    characters: list[CharacterInfo] = field(default_factory=list)
    staff: list[StaffInfo] = field(default_factory=list)
    screenshots: list[DetailImage] = field(default_factory=list)
    banner: DetailImage = field(default_factory=DetailImage)
    source_values: dict[str, dict[str, Any]] = field(default_factory=dict)
    fetched_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> GameDetail:
        if not isinstance(raw, dict):
            return cls()
        data = dict(raw)
        data["tags"] = _build_list(DetailTag, data.get("tags"))
        data["characters"] = _build_list(CharacterInfo, data.get("characters"))
        data["staff"] = _build_list(StaffInfo, data.get("staff"))
        data["screenshots"] = _build_list(DetailImage, data.get("screenshots"))
        data["banner"] = _build(DetailImage, data.get("banner")) or DetailImage()
        for key in ("descriptions", "ratings"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        data["source_values"] = _deserialize_source_values(data.get("source_values"))
        return _build(cls, data) or cls()


def _deserialize_source_values(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for field_name, bucket in raw.items():
        if not isinstance(bucket, dict):
            continue
        key = str(field_name or "").strip()
        cleaned: dict[str, Any] = {}
        for src, val in bucket.items():
            src_key = str(src or "").strip().lower()
            if not src_key:
                continue
            if key == "tags":
                tags = _build_list(DetailTag, val)
                if tags:
                    cleaned[src_key] = tags
            elif key == "developers":
                if isinstance(val, list):
                    devs = [str(item).strip() for item in val if str(item or "").strip()]
                    if devs:
                        cleaned[src_key] = devs
            elif isinstance(val, str) and val.strip():
                cleaned[src_key] = val.strip()
        if cleaned:
            result[key] = cleaned
    return result

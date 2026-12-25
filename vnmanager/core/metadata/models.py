from dataclasses import dataclass, field
from typing import Any, Optional

from core.metadata.detail import GameDetail
from core.model.game_card import normalize_str_list


@dataclass
class MetadataHit:
    """单个数据源的搜索命中条目。"""

    source: str
    id: str
    title: str
    original_title: str = ""
    cn_title: str = ""
    cover_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def candidate_titles(self) -> list[str]:
        return [t for t in (self.title, self.original_title, self.cn_title) if t]


@dataclass
class MetadataRecord:
    """单个数据源或合并后的标准游戏元数据。"""

    source: str
    id: str
    title: str = ""
    original_title: str = ""
    cn_title: str = ""
    en_title: str = ""
    latin_title: str = ""
    description: str = ""
    release_date: str = ""
    rating: float = 0.0
    developers: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    cover_url: str = ""
    source_ids: dict[str, str] = field(default_factory=dict)
    alternate_cover_urls: list[str] = field(default_factory=list)
    detail: Optional[GameDetail] = None

    def __post_init__(self) -> None:
        self.title = str(self.title or "").strip()
        self.original_title = str(self.original_title or "").strip()
        self.cn_title = str(self.cn_title or "").strip()
        self.en_title = str(self.en_title or "").strip()
        self.latin_title = str(self.latin_title or "").strip()
        self.description = str(self.description or "").strip()
        self.release_date = str(self.release_date or "").strip()
        self.cover_url = str(self.cover_url or "").strip()
        self.developers = normalize_str_list(self.developers)
        self.tags = normalize_str_list(self.tags)
        try:
            self.rating = float(self.rating or 0.0)
        except (TypeError, ValueError):
            self.rating = 0.0
        if not self.source_ids and self.source and self.id:
            self.source_ids = {self.source: str(self.id)}

    def candidate_titles(self) -> list[str]:
        return [t for t in (self.title, self.original_title, self.cn_title) if t]

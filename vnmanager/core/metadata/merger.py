import logging
from typing import Any, Optional, Sequence

from core.metadata.matching import SAME_GAME_SIMILARITY_THRESHOLD, are_same_game
from core.metadata.models import MetadataRecord

logger = logging.getLogger(__name__)

SUPPORTED_SOURCES: tuple[str, ...] = ("vndb", "bangumi", "ymgal")
METADATA_FIELDS: tuple[str, ...] = (
    "name",
    "description",
    "cover",
    "rating",
    "release_date",
    "developers",
    "tags",
)


def default_field_priorities() -> dict[str, list[str]]:
    return {field: list(SUPPORTED_SOURCES) for field in METADATA_FIELDS}


def normalize_priority_order(order: Any) -> list[str]:
    result: list[str] = []
    if isinstance(order, (list, tuple)):
        for item in order:
            src = str(item or "").strip().lower()
            if src in SUPPORTED_SOURCES and src not in result:
                result.append(src)
    for src in SUPPORTED_SOURCES:
        if src not in result:
            result.append(src)
    return result


def normalize_field_priorities(raw: Any) -> dict[str, list[str]]:
    defaults = default_field_priorities()
    if not isinstance(raw, dict):
        return defaults
    return {
        field: normalize_priority_order(raw.get(field))
        for field in METADATA_FIELDS
    }


class MetadataMerger:
    """多数据源结果相似度过滤与字段优先级合并器。"""

    @staticmethod
    def filter_consistent_records(
        records: dict[str, MetadataRecord],
        primary_order: Sequence[str] = SUPPORTED_SOURCES,
        threshold: float = SAME_GAME_SIMILARITY_THRESHOLD,
    ) -> dict[str, MetadataRecord]:
        valid = {src: rec for src, rec in records.items() if rec is not None}
        if len(valid) <= 1:
            return valid

        anchor_source = next((src for src in primary_order if src in valid), next(iter(valid)))
        anchor = valid[anchor_source]

        kept: dict[str, MetadataRecord] = {anchor_source: anchor}
        for src, rec in valid.items():
            if src == anchor_source:
                continue
            if are_same_game(anchor, rec, threshold=threshold):
                kept[src] = rec
            else:
                logger.info(
                    "[MetadataMerger] 剔除不一致源 '%s' (%s)，与主源 '%s' (%s) 相似度低于 %.2f",
                    src,
                    rec.title or rec.original_title,
                    anchor_source,
                    anchor.title or anchor.original_title,
                    threshold,
                )
        return kept

    @staticmethod
    def merge(
        records: dict[str, MetadataRecord],
        field_priorities: Optional[dict[str, list[str]]] = None,
        primary_order: Sequence[str] = SUPPORTED_SOURCES,
        similarity_threshold: float = SAME_GAME_SIMILARITY_THRESHOLD,
    ) -> Optional[MetadataRecord]:
        kept = MetadataMerger.filter_consistent_records(
            records,
            primary_order=primary_order,
            threshold=similarity_threshold,
        )
        if not kept:
            return None

        priorities = normalize_field_priorities(field_priorities)
        anchor_source = next((src for src in primary_order if src in kept), next(iter(kept)))
        anchor = kept[anchor_source]

        def _pick(field_name: str, getter, predicate) -> Any:
            for src in priorities[field_name]:
                rec = kept.get(src)
                if rec is None:
                    continue
                val = getter(rec)
                if predicate(val):
                    return val
            return None

        title = _pick("name", lambda r: r.title, bool) or ""
        original_title = _pick("name", lambda r: r.original_title, bool) or ""
        cn_title = _pick("name", lambda r: r.cn_title, bool) or ""
        description = _pick("description", lambda r: r.description, bool) or ""
        release_date = _pick("release_date", lambda r: r.release_date, bool) or ""
        rating = _pick("rating", lambda r: r.rating, lambda v: v > 0.0) or 0.0
        developers = _pick("developers", lambda r: r.developers, bool) or []
        tags = _pick("tags", lambda r: r.tags, bool) or []

        cover_url = _pick("cover", lambda r: r.cover_url, bool) or ""
        alternate_covers: list[str] = []
        for src in priorities["cover"]:
            rec = kept.get(src)
            if rec and rec.cover_url and rec.cover_url != cover_url and rec.cover_url not in alternate_covers:
                alternate_covers.append(rec.cover_url)

        source_ids = {src: rec.id for src, rec in kept.items() if rec.id}

        return MetadataRecord(
            source="mixed" if len(kept) > 1 else anchor.source,
            id=anchor.id,
            title=title,
            original_title=original_title,
            cn_title=cn_title,
            description=description,
            release_date=release_date,
            rating=rating,
            developers=list(developers),
            tags=list(tags),
            cover_url=cover_url,
            source_ids=source_ids,
            alternate_cover_urls=alternate_covers,
        )

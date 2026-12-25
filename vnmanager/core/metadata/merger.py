from datetime import datetime, timezone
import logging
import re
from typing import Any, Iterable, Optional, Sequence

from core.metadata.detail import DetailImage, DetailTag, GameDetail
from core.metadata.matching import SAME_GAME_SIMILARITY_THRESHOLD, are_same_game
from core.metadata.models import MetadataRecord
from core.metadata.tag_translation import is_chinese_language

logger = logging.getLogger(__name__)

SUPPORTED_SOURCES: tuple[str, ...] = ("vndb", "bangumi", "ymgal")
_ZH_TEXT_PRIORITY: tuple[str, ...] = ("bangumi", "ymgal", "vndb")
_DEFAULT_TEXT_PRIORITY: tuple[str, ...] = ("vndb", "bangumi", "ymgal")

_KANA_RE = re.compile(r"[\u3041-\u309f\u30a1-\u30fa]")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_MAX_KANA_RATIO = 0.2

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


def effective_field_priorities(
    language: str,
    user_priorities: Optional[dict[str, list[str]]] = None,
) -> dict[str, list[str]]:
    """结合界面语言与用户自定义优先级；用户改过某字段顺序时以用户设置为准。"""
    defaults = default_field_priorities()
    normalized = normalize_field_priorities(user_priorities)
    lang_text_order = list(_ZH_TEXT_PRIORITY if is_chinese_language(language) else _DEFAULT_TEXT_PRIORITY)
    for field_name in ("name", "description"):
        if normalized[field_name] == defaults[field_name]:
            normalized[field_name] = list(lang_text_order)
    return normalized


def _is_chinese_text(text: str) -> bool:
    """按假名占比区分中日文，允许中文里夹带少量假名人名。"""
    han = len(_HAN_RE.findall(text))
    kana = len(_KANA_RE.findall(text))
    return han > 0 and kana / (han + kana) < _MAX_KANA_RATIO


def select_display_text(
    values_by_source: dict[str, str],
    language: str,
    user_order: Optional[Sequence[str]] = None,
) -> str:
    """按语言或用户覆盖顺序选取首个非空文本（纯函数，不依赖 Qt）。"""
    if not isinstance(values_by_source, dict):
        return ""
    defaults = list(SUPPORTED_SOURCES)
    if user_order is not None:
        normalized_user = normalize_priority_order(list(user_order))
        order = (
            list(_ZH_TEXT_PRIORITY if is_chinese_language(language) else _DEFAULT_TEXT_PRIORITY)
            if normalized_user == defaults
            else normalized_user
        )
    else:
        order = list(_ZH_TEXT_PRIORITY if is_chinese_language(language) else _DEFAULT_TEXT_PRIORITY)

    for src in order:
        text = str(values_by_source.get(src) or "").strip()
        if text:
            return text
    for text in values_by_source.values():
        clean = str(text or "").strip()
        if clean:
            return clean
    return ""


def select_display_name(
    names_by_source: dict[str, str],
    language: str,
    user_order: Optional[Sequence[str]] = None,
) -> str:
    """按界面语言选取展示名称。"""
    return select_display_text(names_by_source, language, user_order=user_order)


def select_display_description(
    detail: GameDetail,
    language: str,
    user_order: Optional[Sequence[str]] = None,
) -> str:
    """按界面语言选取展示简介。"""
    # Bangumi 部分条目的简介是日文原文，默认顺序下先找真正的中文简介
    uses_default_order = user_order is None or normalize_priority_order(list(user_order)) in (
        list(SUPPORTED_SOURCES),
        list(_ZH_TEXT_PRIORITY),
    )
    if is_chinese_language(language) and uses_default_order and isinstance(detail.descriptions, dict):
        chinese = {
            src: text
            for src, text in detail.descriptions.items()
            if _is_chinese_text(str(text or ""))
        }
        if chinese:
            return select_display_text(chinese, language, user_order=user_order)
    return select_display_text(detail.descriptions, language, user_order=user_order)


def strip_sources_from_detail(detail: GameDetail, sources: Iterable[str]) -> GameDetail:
    """移除指定来源在 GameDetail 中的全部字段（用于更换或清除源 ID 时防止旧作品串扰）。"""
    stripped = {str(s or "").strip().lower() for s in sources if str(s or "").strip()}
    if not stripped:
        return detail

    descriptions = {k: v for k, v in detail.descriptions.items() if k not in stripped}
    ratings = {k: v for k, v in detail.ratings.items() if k not in stripped}
    characters = [c for c in detail.characters if c.source not in stripped]
    staff = [s for s in detail.staff if s.source not in stripped]

    tags = list(detail.tags)
    tags_source = detail.tags_source
    if tags_source in stripped:
        tags = []
        tags_source = ""

    release_date = detail.release_date
    release_date_source = detail.release_date_source
    if release_date_source in stripped:
        release_date = ""
        release_date_source = ""

    drop_vndb = "vndb" in stripped
    source_values: dict[str, dict[str, Any]] = {}
    if isinstance(detail.source_values, dict):
        for field_name, bucket in detail.source_values.items():
            if not isinstance(bucket, dict):
                continue
            filtered = {k: v for k, v in bucket.items() if k not in stripped}
            if filtered:
                source_values[field_name] = filtered

    return GameDetail(
        descriptions=descriptions,
        ratings=ratings,
        release_date=release_date,
        release_date_source=release_date_source,
        length=0 if drop_vndb else detail.length,
        length_minutes=0 if drop_vndb else detail.length_minutes,
        engine="" if drop_vndb else detail.engine,
        steam_id="" if drop_vndb else detail.steam_id,
        tags=tags,
        tags_source=tags_source,
        characters=characters,
        staff=staff,
        screenshots=[] if drop_vndb else list(detail.screenshots),
        banner=DetailImage()
        if drop_vndb
        else DetailImage(
            url=detail.banner.url,
            thumbnail_url=detail.banner.thumbnail_url,
            local_path=detail.banner.local_path,
            sensitive=detail.banner.sensitive,
        ),
        source_values=source_values,
        fetched_at=detail.fetched_at,
    )


def merge_details(
    kept_records: dict[str, MetadataRecord],
    *,
    priorities: dict[str, list[str]],
    existing_detail: Optional[GameDetail] = None,
) -> GameDetail:
    """合并各源 GameDetail；角色与制作人员整组取自单一源，未成功源保留旧数据。"""
    base = existing_detail or GameDetail()

    descriptions = dict(base.descriptions)
    ratings = dict(base.ratings)
    source_values: dict[str, dict[str, Any]] = {}
    if isinstance(base.source_values, dict):
        for field_name, bucket in base.source_values.items():
            if isinstance(bucket, dict):
                source_values[field_name] = dict(bucket)

    def _set_sv(field_name: str, src: str, val: Any) -> None:
        if val is None:
            return
        if isinstance(val, str) and not val.strip():
            return
        if isinstance(val, list) and not val:
            return
        source_values.setdefault(field_name, {})[src] = val

    for src, rec in kept_records.items():
        if rec.detail is not None:
            for k, v in rec.detail.descriptions.items():
                if str(v or "").strip():
                    descriptions[k] = str(v).strip()
            for k, v in rec.detail.ratings.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0.0:
                    ratings[k] = float(v)
        else:
            if rec.description.strip():
                descriptions[src] = rec.description.strip()
            if rec.rating > 0.0:
                ratings[src] = float(rec.rating)

        orig = rec.original_title or rec.title
        if orig:
            _set_sv("original_title", src, orig.strip())
        if rec.cn_title:
            _set_sv("cn_title", src, rec.cn_title.strip())
        if rec.en_title:
            _set_sv("en_title", src, rec.en_title.strip())
        if rec.latin_title:
            _set_sv("latin_title", src, rec.latin_title.strip())
        if rec.developers:
            _set_sv("developers", src, list(rec.developers))
        rel_date = (rec.detail.release_date if rec.detail else "") or rec.release_date
        if rel_date:
            _set_sv("release_date", src, rel_date.strip())
        if rec.detail is not None and rec.detail.tags:
            _set_sv("tags", src, list(rec.detail.tags))
        elif rec.tags:
            _set_sv("tags", src, [DetailTag(name=t) for t in rec.tags if t])
        if rec.cover_url:
            _set_sv("cover", src, rec.cover_url.strip())

    def _pick_release_date() -> tuple[str, str]:
        for src in priorities["release_date"]:
            rec = kept_records.get(src)
            if rec is None:
                continue
            val = (rec.detail.release_date if rec.detail else "") or rec.release_date
            if val:
                return val, src
        return base.release_date, base.release_date_source

    def _pick_group(attr: str, order: Sequence[str]):
        for src in order:
            rec = kept_records.get(src)
            if rec is None or rec.detail is None:
                continue
            group = getattr(rec.detail, attr)
            if group:
                return list(group)
        return list(getattr(base, attr))

    # 角色与制作人员整组取自一个源，避免跨源译名重复
    group_order = priorities.get("description") or list(SUPPORTED_SOURCES)
    characters = _pick_group("characters", group_order)
    staff = _pick_group("staff", group_order)

    vndb_rec = kept_records.get("vndb")
    vndb_detail = vndb_rec.detail if vndb_rec is not None else None

    length = vndb_detail.length if (vndb_detail and vndb_detail.length > 0) else base.length
    length_minutes = (
        vndb_detail.length_minutes
        if (vndb_detail and vndb_detail.length_minutes > 0)
        else base.length_minutes
    )
    engine = vndb_detail.engine if (vndb_detail and vndb_detail.engine) else base.engine
    steam_id = vndb_detail.steam_id if (vndb_detail and vndb_detail.steam_id) else base.steam_id
    screenshots = (
        list(vndb_detail.screenshots)
        if (vndb_detail and vndb_detail.screenshots)
        else list(base.screenshots)
    )

    if vndb_detail and vndb_detail.tags:
        tags = list(vndb_detail.tags)
        tags_source = "vndb"
    else:
        tags = list(base.tags)
        tags_source = base.tags_source
        for src in priorities.get("tags") or list(SUPPORTED_SOURCES):
            rec = kept_records.get(src)
            if rec is not None and rec.detail is not None and rec.detail.tags:
                tags = list(rec.detail.tags)
                tags_source = src
                break

    release_date, release_date_source = _pick_release_date()

    banner = DetailImage(
        url=base.banner.url,
        thumbnail_url=base.banner.thumbnail_url,
        local_path=base.banner.local_path,
        sensitive=base.banner.sensitive,
    )

    return GameDetail(
        descriptions=descriptions,
        ratings=ratings,
        release_date=release_date,
        release_date_source=release_date_source,
        length=length,
        length_minutes=length_minutes,
        engine=engine,
        steam_id=steam_id,
        tags=tags,
        tags_source=tags_source,
        characters=characters,
        staff=staff,
        screenshots=screenshots,
        banner=banner,
        source_values=source_values,
        fetched_at=datetime.now(timezone.utc).isoformat(),
    )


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
        *,
        skip_similarity_filter: bool = False,
        existing_detail: Optional[GameDetail] = None,
        language: str = "",
    ) -> Optional[MetadataRecord]:
        if skip_similarity_filter:
            kept = {src: rec for src, rec in records.items() if rec is not None}
        else:
            kept = MetadataMerger.filter_consistent_records(
                records,
                primary_order=primary_order,
                threshold=similarity_threshold,
            )
        if not kept:
            return None

        priorities = (
            effective_field_priorities(language, field_priorities)
            if language
            else normalize_field_priorities(field_priorities)
        )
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
        detail = merge_details(kept, priorities=priorities, existing_detail=existing_detail)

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
            detail=detail,
        )

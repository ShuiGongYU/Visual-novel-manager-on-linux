from __future__ import annotations

from datetime import date
from pathlib import Path
import re
from typing import Any, Iterable, Optional, Sequence

from core.metadata.detail import DetailTag, GameDetail
from core.metadata.tag_translation import is_chinese_language
from core.model.game_card import GameCard, normalize_str_list

SUPPORTED_META_SOURCES: tuple[str, ...] = ("vndb", "bangumi", "ymgal")

LOCKABLE_FIELDS: tuple[str, ...] = (
    "original_title",
    "description",
    "developers",
    "release_date",
    "tags",
    "cover",
    "banner",
    "length_minutes",
    "engine",
)

SELECTABLE_SOURCE_FIELDS: tuple[str, ...] = (
    "original_title",
    "description",
    "developers",
    "release_date",
    "tags",
    "cover",
)

_LIST_FIELDS = frozenset({"developers", "tags"})
_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")


def split_comma_list(raw: Any) -> list[str]:
    """按中英文逗号拆分并清洗为去重字符串列表。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = re.split(r"[,，]", raw)
        return normalize_str_list(parts)
    if isinstance(raw, (list, tuple, set)):
        return normalize_str_list(raw)
    return []


def is_valid_release_date(value: str) -> bool:
    """校验 YYYY / YYYY-MM / YYYY-MM-DD 格式及真实日历日期，空串合法。"""
    text = str(value or "").strip()
    if not text:
        return True
    match = _DATE_RE.fullmatch(text)
    if not match:
        return False
    year = int(match.group(1))
    month = int(match.group(2)) if match.group(2) else 1
    day = int(match.group(3)) if match.group(3) else 1
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


def normalize_lock_value(field: str, value: Any) -> tuple[bool, Any]:
    """校验并规范化单个可锁字段的值，返回 (是否合法, 规范值)。"""
    key = str(field or "").strip()
    if key not in LOCKABLE_FIELDS:
        return False, None

    if key in _LIST_FIELDS:
        if value is None:
            return True, []
        if isinstance(value, (list, tuple, set)):
            return True, normalize_str_list(value)
        if isinstance(value, str):
            return True, split_comma_list(value)
        return False, None

    if key == "length_minutes":
        if isinstance(value, bool):
            return False, None
        if value is None or value == "":
            return True, 0
        try:
            minutes = int(value)
        except (TypeError, ValueError, OverflowError):
            return False, None
        if minutes < 0:
            return False, None
        return True, minutes

    if value is None:
        return True, ""
    if not isinstance(value, str):
        return False, None

    if key == "release_date":
        clean = value.strip()
        if not is_valid_release_date(clean):
            return False, None
        return True, clean

    return True, value.strip()


def normalize_meta_locks(raw: Any) -> dict[str, Any]:
    """清洗锁定表，丢弃非法字段或非法类型值。"""
    if not isinstance(raw, dict):
        return {}
    result: dict[str, Any] = {}
    for field_name, value in raw.items():
        key = str(field_name or "").strip()
        ok, normalized = normalize_lock_value(key, value)
        if ok:
            result[key] = normalized
    return result


def normalize_meta_field_sources(raw: Any) -> dict[str, str]:
    """清洗字段指定来源映射，仅保留允许选源的字段和受支持来源。"""
    if not isinstance(raw, dict):
        return {}
    result: dict[str, str] = {}
    for field_name, src in raw.items():
        key = str(field_name or "").strip()
        source = str(src or "").strip().lower()
        if key in SELECTABLE_SOURCE_FIELDS and source in SUPPORTED_META_SOURCES:
            result[key] = source
    return result


def normalize_meta_locked_sources(raw: Any) -> list[str]:
    """清洗锁定来源列表，去重并丢弃未知来源。"""
    if not isinstance(raw, (list, tuple, set)):
        return []
    result: list[str] = []
    for item in raw:
        source = str(item or "").strip().lower()
        if source in SUPPORTED_META_SOURCES and source not in result:
            result.append(source)
    return result


def _source_bucket(detail: GameDetail, field: str) -> dict[str, Any]:
    if field == "description":
        return detail.descriptions if isinstance(detail.descriptions, dict) else {}
    sv = detail.source_values if isinstance(detail.source_values, dict) else {}
    bucket = sv.get(field)
    return bucket if isinstance(bucket, dict) else {}


def available_sources_for_field(detail: GameDetail, field: str) -> list[str]:
    """返回在当前资料中确实有该字段非空数据的来源列表。"""
    key = str(field or "").strip()
    if key not in SELECTABLE_SOURCE_FIELDS:
        return []
    bucket = _source_bucket(detail, key)
    return [src for src in SUPPORTED_META_SOURCES if _is_filled(bucket.get(src))]


def _is_filled(value: Any) -> bool:
    return bool(value.strip()) if isinstance(value, str) else isinstance(value, list) and bool(value)


def _preferred_value(card: Optional[GameCard], detail: GameDetail, field: str) -> Any:
    """返回该游戏为字段指定的来源值，未指定或无数据时为 None。"""
    source = card.meta_field_sources.get(field, "") if card is not None else ""
    value = _source_bucket(detail, field).get(source) if source else None
    return value if _is_filled(value) else None


def _pick_source_value(
    card: Optional[GameCard],
    detail: GameDetail,
    field: str,
    fallback_order: Sequence[str] = SUPPORTED_META_SOURCES,
) -> Any:
    preferred = _preferred_value(card, detail, field)
    if preferred is not None:
        return preferred
    bucket = _source_bucket(detail, field)
    return next((bucket[src] for src in fallback_order if _is_filled(bucket.get(src))), None)


def resolve_effective_original_title(
    card: Optional[GameCard],
    detail: GameDetail,
    order: Sequence[str] = SUPPORTED_META_SOURCES,
) -> str:
    if card is not None and "original_title" in card.meta_locks:
        return str(card.meta_locks["original_title"] or "")
    picked = _pick_source_value(card, detail, "original_title", order)
    if isinstance(picked, str) and picked.strip():
        return picked.strip()
    return str(card.ogtitle or "").strip() if card is not None else ""


def resolve_effective_description(
    card: Optional[GameCard],
    detail: GameDetail,
    language: str,
    user_order: Optional[Sequence[str]] = None,
) -> str:
    from core.metadata.merger import select_display_description

    if card is not None and "description" in card.meta_locks:
        return str(card.meta_locks["description"] or "")
    preferred = _preferred_value(card, detail, "description")
    if isinstance(preferred, str):
        return preferred.strip()
    return select_display_description(detail, language, user_order=user_order)


def resolve_effective_developers(
    card: Optional[GameCard],
    detail: GameDetail,
    order: Sequence[str] = SUPPORTED_META_SOURCES,
) -> list[str]:
    if card is not None and "developers" in card.meta_locks:
        return list(card.meta_locks["developers"] or [])
    picked = _pick_source_value(card, detail, "developers", order)
    if isinstance(picked, list) and picked:
        return normalize_str_list(picked)
    return list(card.developers) if card is not None else []


def resolve_effective_release_date(card: Optional[GameCard], detail: GameDetail) -> str:
    if card is not None and "release_date" in card.meta_locks:
        return str(card.meta_locks["release_date"] or "")
    # detail.release_date 已按全局优先级选好，仅在缺失时才取其他来源
    picked = (
        _preferred_value(card, detail, "release_date")
        or detail.release_date
        or _pick_source_value(card, detail, "release_date")
    )
    return str(picked or "").strip()


def resolve_effective_tags(card: Optional[GameCard], detail: GameDetail) -> list[DetailTag]:
    """解析生效的资料标签；锁定时同名标签保留原剧透/敏感属性，新增默认无剧透。"""
    picked = _preferred_value(card, detail, "tags") or detail.tags or _pick_source_value(card, detail, "tags")
    source_tags = [t for t in picked or [] if isinstance(t, DetailTag)]

    if card is None or "tags" not in card.meta_locks:
        return source_tags

    locked_names = normalize_str_list(card.meta_locks["tags"])
    if not locked_names:
        return []

    # 建原标签属性索引，优先来自当前详情生效标签，再补查所有 source_values
    attr_by_name: dict[str, DetailTag] = {}
    sv_tags = _source_bucket(detail, "tags")
    for bucket_list in sv_tags.values():
        if not isinstance(bucket_list, list):
            continue
        for tag in bucket_list:
            if isinstance(tag, DetailTag) and tag.name:
                attr_by_name.setdefault(tag.name.casefold(), tag)
    for tag in source_tags:
        if isinstance(tag, DetailTag) and tag.name:
            attr_by_name[tag.name.casefold()] = tag

    resolved: list[DetailTag] = []
    for name in locked_names:
        existing = attr_by_name.get(name.casefold())
        if existing is not None:
            resolved.append(
                DetailTag(
                    name=name,
                    spoiler=int(existing.spoiler or 0),
                    sensitive=bool(existing.sensitive),
                    category=str(existing.category or ""),
                    rating=float(existing.rating or 0.0),
                )
            )
        else:
            resolved.append(DetailTag(name=name, spoiler=0, sensitive=False))
    return resolved


def resolve_effective_banner_path(card: Optional[GameCard], detail: GameDetail) -> str:
    """解析生效的横幅本地路径：锁定值 > 手动 layout_path > 自动横幅。"""
    if card is not None and "banner" in card.meta_locks:
        return str(card.meta_locks["banner"] or "").strip()
    if card is not None and card.layout_path:
        return str(card.layout_path).strip()
    return str(detail.banner.local_path or "").strip()


def resolve_effective_length_minutes(card: Optional[GameCard], detail: GameDetail) -> int:
    if card is not None and "length_minutes" in card.meta_locks:
        try:
            return max(0, int(card.meta_locks["length_minutes"] or 0))
        except (TypeError, ValueError):
            return 0
    return max(0, int(detail.length_minutes or 0))


def resolve_effective_engine(card: Optional[GameCard], detail: GameDetail) -> str:
    if card is not None and "engine" in card.meta_locks:
        return str(card.meta_locks["engine"] or "").strip()
    return str(detail.engine or "").strip()


def has_effective_detail(card: Optional[GameCard], detail: GameDetail) -> bool:
    """判断游戏详情页是否已有可展示内容（含锁定字段）。"""
    if (
        detail.descriptions
        or detail.ratings
        or detail.release_date
        or detail.length > 0
        or detail.length_minutes > 0
        or detail.engine
        or detail.tags
        or detail.characters
        or detail.staff
        or detail.screenshots
        or detail.banner.local_path
    ):
        return True
    if card is None:
        return False
    for key, val in card.meta_locks.items():
        if key == "length_minutes":
            if isinstance(val, int) and val > 0:
                return True
        elif isinstance(val, str) and val.strip():
            return True
        elif isinstance(val, list) and val:
            return True
    return False


def is_auto_named_by_path(name: str, path: str) -> bool:
    """判断游戏名是否与可执行文件 stem 或任一上级目录名（原样或提取后）一致。"""
    from core.importing.name_extractor import NameExtractor

    clean_name = str(name or "").strip()
    clean_path = str(path or "").strip()
    if not clean_name or not clean_path:
        return False

    name_forms = {clean_name.casefold()}
    extracted_name = NameExtractor.extract(clean_name)
    if extracted_name:
        name_forms.add(extracted_name.casefold())

    p = Path(clean_path)
    candidates: list[str] = []
    if p.stem:
        candidates.append(p.stem)
    for parent in p.parents:
        if parent.name:
            candidates.append(parent.name)

    for raw in candidates:
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.casefold() in name_forms:
            return True
        extracted = NameExtractor.extract(stripped)
        if extracted and extracted.casefold() in name_forms:
            return True
    return False


def is_manual_name(card: Optional[GameCard]) -> bool:
    """三态标记优先；旧数据（None）按路径推断是否手动命名。"""
    if card is None:
        return False
    if isinstance(card.manual_name, bool):
        return card.manual_name
    return not is_auto_named_by_path(card.name, card.path)


def effective_title_language(title_language: str, app_language: str) -> str:
    """将标题语言设置解析为实际使用的 zh / ja / en。"""
    raw = str(title_language or "").strip()
    if raw in ("zh", "ja", "en"):
        return raw
    return "zh" if is_chinese_language(app_language) else "en"


def resolve_display_title(
    card: Optional[GameCard],
    detail: GameDetail,
    *,
    title_language: str = "follow_app",
    app_language: str = "",
    name_order: Optional[Sequence[str]] = None,
) -> str:
    """解析用于展示的游戏标题；手动命名始终保留条目名。"""
    if card is None:
        return ""
    fallback = str(card.name or "")
    if is_manual_name(card):
        return fallback

    order = tuple(name_order) if name_order else SUPPORTED_META_SOURCES
    lang = effective_title_language(title_language, app_language)
    orig = resolve_effective_original_title(card, detail, order)

    if lang == "ja":
        return orig or fallback
    fields = ("cn_title",) if lang == "zh" else ("en_title", "latin_title")
    for field_name in fields:
        picked = _pick_source_value(card, detail, field_name, order)
        if picked:
            return str(picked)
    return orig or fallback


def format_display_subtitle(developers: Sequence[str], prefix: str) -> str:
    """副标题优先显示逗号连接的开发商，无开发商时回退前缀。"""
    cleaned = [str(d or "").strip() for d in (developers or ()) if str(d or "").strip()]
    if cleaned:
        return ", ".join(cleaned)
    return str(prefix or "")

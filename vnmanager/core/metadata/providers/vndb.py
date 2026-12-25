from collections import Counter
import concurrent.futures
import logging
import re
import threading
from typing import Any, Optional

import requests

from core import config
from core.metadata.detail import (
    CharacterInfo,
    DetailImage,
    DetailTag,
    GameDetail,
    SENSITIVE_IMAGE_THRESHOLD,
    StaffInfo,
)
from core.metadata.models import MetadataHit, MetadataRecord
from core.metadata.rate_limiter import SlidingWindowRateLimiter
from core.model.game_card import normalize_str_list

logger = logging.getLogger(__name__)

_ZH_LANGS = ("zh-Hans", "zh", "zh-Hant")
_STEAM_APP_URL_RE = re.compile(r"/app/(\d+)")
_NON_GAME_RELEASE_RE = re.compile(r"\b(soundtrack|ost|artbook|demo|trial|wallpaper)\b", re.IGNORECASE)
_MAX_RELEASE_PAGES = 5
_MAX_CHARACTER_PAGES = 10
_PAGE_RESULTS = 100

_VN_FIELDS = (
    "id, title, titles.lang, titles.title, titles.latin, "
    "released, languages, image.url, "
    "description, rating, votecount, length, length_minutes, "
    "developers.name, "
    "tags.name, tags.rating, tags.spoiler, tags.category, "
    "screenshots.url, screenshots.thumbnail, screenshots.sexual, screenshots.violence, "
    "staff.id, staff.name, staff.original, staff.role, staff.note, "
    "va.staff.id, va.staff.name, va.staff.original, va.character.id, va.note"
)

_RELEASE_FIELDS = (
    "id, title, engine, patch, "
    "extlinks.name, extlinks.id, extlinks.url, "
    "vns.id, vns.rtype"
)

_CHARACTER_FIELDS = (
    "id, name, original, description, "
    "image.url, image.sexual, image.violence, "
    "birthday, blood_type, height, weight, bust, waist, hips, "
    "vns.id, vns.role"
)


def _to_float(val: Any, default: float = 0.0) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _is_sensitive_image(img: Any) -> bool:
    if not isinstance(img, dict):
        return False
    sexual = _to_float(img.get("sexual"), 0.0)
    violence = _to_float(img.get("violence"), 0.0)
    return sexual >= SENSITIVE_IMAGE_THRESHOLD or violence >= SENSITIVE_IMAGE_THRESHOLD


def _extract_titles(vn: dict[str, Any]) -> tuple[str, str, str, str]:
    main_title = str(vn.get("title") or "").strip()
    original_title = ""
    cn_title = ""
    en_title = ""
    titles = vn.get("titles") or []
    if isinstance(titles, list):
        for entry in titles:
            if not isinstance(entry, dict):
                continue
            lang = str(entry.get("lang") or "").strip()
            text = str(entry.get("title") or "").strip()
            if not text:
                continue
            if lang == "ja" and not original_title:
                original_title = text
            elif lang in _ZH_LANGS and not cn_title:
                cn_title = text
            elif lang == "en" and not en_title:
                en_title = text
    if not original_title:
        original_title = main_title
    return main_title, original_title, cn_title, en_title


def _extract_developers(vn: dict[str, Any]) -> list[str]:
    raw = vn.get("developers") or []
    if not isinstance(raw, list):
        return []
    return normalize_str_list(
        [item.get("name", "") for item in raw if isinstance(item, dict) and item.get("name")]
    )


def _extract_tags(vn: dict[str, Any]) -> list[str]:
    raw = vn.get("tags") or []
    if not isinstance(raw, list):
        return []
    return normalize_str_list(
        [item.get("name", "") for item in raw if isinstance(item, dict) and item.get("name")]
    )


def _extract_detail_tags(vn: dict[str, Any]) -> list[DetailTag]:
    raw = vn.get("tags") or []
    if not isinstance(raw, list):
        return []
    result: list[DetailTag] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        category = str(item.get("category") or "").strip()
        result.append(
            DetailTag(
                name=name,
                spoiler=_to_int(item.get("spoiler"), 0),
                sensitive=(category == "ero"),
                category=category,
                rating=round(_to_float(item.get("rating"), 0.0), 2),
            )
        )
    result.sort(key=lambda t: t.rating, reverse=True)
    return result


def _extract_screenshots(vn: dict[str, Any]) -> list[DetailImage]:
    raw = vn.get("screenshots") or []
    if not isinstance(raw, list):
        return []
    shots: list[DetailImage] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        thumb = str(item.get("thumbnail") or "").strip()
        shots.append(
            DetailImage(
                url=url,
                thumbnail_url=thumb,
                sensitive=_is_sensitive_image(item),
            )
        )
    return shots


def _extract_staff(vn: dict[str, Any], source: str) -> list[StaffInfo]:
    raw = vn.get("staff") or []
    if not isinstance(raw, list):
        return []
    result: list[StaffInfo] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        original = str(item.get("original") or "").strip()
        if not name and not original:
            continue
        result.append(
            StaffInfo(
                source=source,
                id=str(item.get("id") or "").strip(),
                name=name or original,
                original_name=original,
                role=str(item.get("role") or "").strip(),
                note=str(item.get("note") or "").strip(),
            )
        )
    return result


def _extract_va_map(vn: dict[str, Any]) -> dict[str, list[str]]:
    raw = vn.get("va") or []
    if not isinstance(raw, list):
        return {}
    mapping: dict[str, list[str]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        char = entry.get("character")
        staff = entry.get("staff")
        if not isinstance(char, dict) or not isinstance(staff, dict):
            continue
        cid = str(char.get("id") or "").strip()
        va_name = str(staff.get("original") or staff.get("name") or "").strip()
        if not cid or not va_name:
            continue
        names = mapping.setdefault(cid, [])
        if va_name not in names:
            names.append(va_name)
    return mapping


def _extract_steam_app_id(extlink: dict[str, Any]) -> str:
    raw_id = str(extlink.get("id") or "").strip()
    if raw_id.isdigit():
        return raw_id
    raw_url = str(extlink.get("url") or "").strip()
    match = _STEAM_APP_URL_RE.search(raw_url)
    return match.group(1) if match else ""


def _pick_release_engine_and_steam_id(releases: list[dict[str, Any]], vn_id: str) -> tuple[str, str]:
    engines: Counter[str] = Counter()
    steam_candidates: list[tuple[int, str]] = []

    for rel in releases:
        if not isinstance(rel, dict):
            continue
        engine = str(rel.get("engine") or "").strip()
        if engine:
            engines[engine] += 1

        extlinks = rel.get("extlinks") or []
        if not isinstance(extlinks, list):
            continue
        steam_id = ""
        for link in extlinks:
            if not isinstance(link, dict):
                continue
            if str(link.get("name") or "").strip().lower() == "steam":
                steam_id = _extract_steam_app_id(link)
                if steam_id:
                    break
        if not steam_id:
            continue

        # 完整版非补丁、非原声集/试玩版的 Steam 发行优先级最高
        rtype = ""
        vns = rel.get("vns") or []
        if isinstance(vns, list):
            for entry in vns:
                if isinstance(entry, dict) and str(entry.get("id") or "").strip() == vn_id:
                    rtype = str(entry.get("rtype") or "").strip().lower()
                    break
        title = str(rel.get("title") or "")
        is_patch = bool(rel.get("patch"))
        is_non_game = bool(_NON_GAME_RELEASE_RE.search(title))
        score = 0
        if rtype == "complete":
            score += 4
        elif rtype == "trial":
            score -= 4
        if is_patch:
            score -= 3
        if is_non_game:
            score -= 3
        steam_candidates.append((score, steam_id))

    best_engine = engines.most_common(1)[0][0] if engines else ""
    best_steam_id = ""
    if steam_candidates:
        steam_candidates.sort(key=lambda item: item[0], reverse=True)
        best_steam_id = steam_candidates[0][1]
    return best_engine, best_steam_id


def _format_birthday(raw: Any) -> str:
    if not isinstance(raw, list) or len(raw) < 2:
        return ""
    month = _to_int(raw[0], 0)
    day = _to_int(raw[1], 0)
    if month <= 0 or day <= 0:
        return ""
    return f"{month:02d}-{day:02d}"


def _format_measurements(char: dict[str, Any]) -> str:
    bust = _to_int(char.get("bust"), 0)
    waist = _to_int(char.get("waist"), 0)
    hips = _to_int(char.get("hips"), 0)
    if not (bust or waist or hips):
        return ""
    parts = []
    if bust:
        parts.append(f"B{bust}")
    if waist:
        parts.append(f"W{waist}")
    if hips:
        parts.append(f"H{hips}")
    return "/".join(parts)


class VndbProvider:
    """VNDB API v2 元数据源实现。"""

    source = "vndb"

    def __init__(
        self,
        api_url: str = config.VNDB_API_URL,
        timeout: float = 10.0,
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.timeout = float(timeout)
        self._rate_limiter = rate_limiter

    def _post_json(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        cancel_event: Optional[threading.Event] = None,
    ) -> Optional[dict[str, Any]]:
        if cancel_event is not None and cancel_event.is_set():
            return None
        if self._rate_limiter is not None and not self._rate_limiter.acquire(cancel_event=cancel_event):
            return None
        if cancel_event is not None and cancel_event.is_set():
            return None
        response = requests.post(f"{self.api_url}{path}", json=payload, timeout=self.timeout)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None

    def search(self, name: str, limit: int = 15) -> list[MetadataHit]:
        try:
            return self.search_or_raise(name, limit)
        except Exception as exc:
            logger.error("[VNDB] 搜索 '%s' 失败: %s", name, exc)
            return []

    def search_or_raise(self, name: str, limit: int = 15) -> list[MetadataHit]:
        """同 search，但网络失败时抛出异常。"""
        query = str(name or "").strip()
        if not query:
            return []

        payload = {
            "filters": ["search", "=", query],
            "fields": "id, title, titles.lang, titles.title, image.url",
            "results": limit,
            "sort": "searchrank",
        }
        data = self._post_json("/vn", payload)
        if not data:
            return []

        hits: list[MetadataHit] = []
        for vn in data.get("results") or []:
            if not isinstance(vn, dict):
                continue
            vid = str(vn.get("id") or "").strip()
            if not vid:
                continue
            main_title, original_title, cn_title, _ = _extract_titles(vn)
            raw_image = vn.get("image")
            cover_url = str(raw_image.get("url") or "").strip() if isinstance(raw_image, dict) else ""
            hits.append(
                MetadataHit(
                    source=self.source,
                    id=vid,
                    title=main_title or original_title or vid,
                    original_title=original_title,
                    cn_title=cn_title,
                    cover_url=cover_url,
                )
            )
        return hits

    def _fetch_releases(
        self,
        vid: str,
        *,
        cancel_event: Optional[threading.Event] = None,
    ) -> tuple[str, str]:
        releases: list[dict[str, Any]] = []
        try:
            for page in range(1, _MAX_RELEASE_PAGES + 1):
                if cancel_event is not None and cancel_event.is_set():
                    break
                data = self._post_json(
                    "/release",
                    {
                        "filters": ["vn", "=", ["id", "=", vid]],
                        "fields": _RELEASE_FIELDS,
                        "results": _PAGE_RESULTS,
                        "page": page,
                    },
                    cancel_event=cancel_event,
                )
                if not data:
                    break
                items = data.get("results") or []
                if isinstance(items, list):
                    releases.extend(item for item in items if isinstance(item, dict))
                if not data.get("more"):
                    break
        except Exception as exc:
            logger.warning("[VNDB] 拉取条目 '%s' 发行版失败: %s", vid, exc)
            return "", ""
        return _pick_release_engine_and_steam_id(releases, vid)

    def _fetch_characters(
        self,
        vid: str,
        va_map: dict[str, list[str]],
        *,
        cancel_event: Optional[threading.Event] = None,
    ) -> list[CharacterInfo]:
        raw_chars: list[dict[str, Any]] = []
        try:
            for page in range(1, _MAX_CHARACTER_PAGES + 1):
                if cancel_event is not None and cancel_event.is_set():
                    break
                data = self._post_json(
                    "/character",
                    {
                        "filters": ["vn", "=", ["id", "=", vid]],
                        "fields": _CHARACTER_FIELDS,
                        "results": _PAGE_RESULTS,
                        "page": page,
                    },
                    cancel_event=cancel_event,
                )
                if not data:
                    break
                items = data.get("results") or []
                if isinstance(items, list):
                    raw_chars.extend(item for item in items if isinstance(item, dict))
                if not data.get("more"):
                    break
        except Exception as exc:
            logger.warning("[VNDB] 拉取条目 '%s' 角色失败: %s", vid, exc)
            return []

        characters: list[CharacterInfo] = []
        for ch in raw_chars:
            cid = str(ch.get("id") or "").strip()
            name = str(ch.get("name") or "").strip()
            original = str(ch.get("original") or "").strip()
            if not cid and not name and not original:
                continue

            role = ""
            vns = ch.get("vns") or []
            if isinstance(vns, list):
                for entry in vns:
                    if isinstance(entry, dict) and str(entry.get("id") or "").strip() == vid:
                        role = str(entry.get("role") or "").strip()
                        break

            raw_img = ch.get("image")
            image = DetailImage()
            if isinstance(raw_img, dict) and raw_img.get("url"):
                image = DetailImage(
                    url=str(raw_img.get("url") or "").strip(),
                    sensitive=_is_sensitive_image(raw_img),
                )

            characters.append(
                CharacterInfo(
                    source=self.source,
                    id=cid,
                    name=name or original,
                    original_name=original,
                    role=role,
                    voice_actors=list(va_map.get(cid, [])),
                    description=str(ch.get("description") or "").strip(),
                    birthday=_format_birthday(ch.get("birthday")),
                    blood_type=str(ch.get("blood_type") or "").strip().upper(),
                    height=_to_int(ch.get("height"), 0),
                    weight=_to_int(ch.get("weight"), 0),
                    measurements=_format_measurements(ch),
                    image=image,
                )
            )
        return characters

    def fetch(
        self,
        item_id: str,
        *,
        cancel_event: Optional[threading.Event] = None,
    ) -> Optional[MetadataRecord]:
        vid = str(item_id or "").strip()
        if not vid:
            return None

        payload = {
            "filters": ["id", "=", vid],
            "fields": _VN_FIELDS,
        }
        try:
            data = self._post_json("/vn", payload, cancel_event=cancel_event)
        except Exception as exc:
            logger.error("[VNDB] 拉取条目 '%s' 失败: %s", vid, exc)
            return None

        if not data:
            return None
        results = data.get("results") or []
        if not isinstance(results, list) or not results or not isinstance(results[0], dict):
            logger.info("[VNDB] 未找到条目 '%s'", vid)
            return None

        vn = results[0]
        resolved_id = str(vn.get("id") or vid).strip()
        main_title, original_title, cn_title, en_title = _extract_titles(vn)
        raw_rating = _to_float(vn.get("rating"), 0.0)
        rating = round(raw_rating / 10.0, 2) if raw_rating > 10 else raw_rating

        raw_image = vn.get("image")
        cover_url = str(raw_image.get("url") or "").strip() if isinstance(raw_image, dict) else ""

        description = str(vn.get("description") or "").strip()
        release_date = str(vn.get("released") or "").strip()
        length = _to_int(vn.get("length"), 0)
        length_minutes = _to_int(vn.get("length_minutes"), 0)
        detail_tags = _extract_detail_tags(vn)
        screenshots = _extract_screenshots(vn)
        staff = _extract_staff(vn, self.source)
        va_map = _extract_va_map(vn)

        engine, steam_id = "", ""
        characters: list[CharacterInfo] = []
        if cancel_event is None or not cancel_event.is_set():
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                rel_fut = pool.submit(self._fetch_releases, resolved_id, cancel_event=cancel_event)
                char_fut = pool.submit(
                    self._fetch_characters, resolved_id, va_map, cancel_event=cancel_event
                )
                try:
                    engine, steam_id = rel_fut.result()
                except Exception as exc:
                    logger.warning("[VNDB] 发行版任务异常 '%s': %s", resolved_id, exc)
                try:
                    characters = char_fut.result()
                except Exception as exc:
                    logger.warning("[VNDB] 角色任务异常 '%s': %s", resolved_id, exc)

        detail = GameDetail(
            descriptions={self.source: description} if description else {},
            ratings={self.source: rating} if rating > 0.0 else {},
            release_date=release_date,
            release_date_source=self.source if release_date else "",
            length=length,
            length_minutes=length_minutes,
            engine=engine,
            steam_id=steam_id,
            tags=detail_tags,
            tags_source=self.source if detail_tags else "",
            characters=characters,
            staff=staff,
            screenshots=screenshots,
        )

        return MetadataRecord(
            source=self.source,
            id=resolved_id,
            title=main_title or original_title,
            original_title=original_title,
            cn_title=cn_title,
            en_title=en_title,
            # VNDB 主标题即罗马字标题
            latin_title=main_title,
            description=description,
            release_date=release_date,
            rating=rating,
            developers=_extract_developers(vn),
            tags=_extract_tags(vn),
            cover_url=cover_url,
            detail=detail,
        )

import logging
from typing import Any, Optional

import requests

from core import config
from core.metadata.models import MetadataHit, MetadataRecord
from core.model.game_card import normalize_str_list

logger = logging.getLogger(__name__)

_ZH_LANGS = ("zh-Hans", "zh", "zh-Hant")


def _extract_titles(vn: dict[str, Any]) -> tuple[str, str, str]:
    main_title = str(vn.get("title") or "").strip()
    original_title = ""
    cn_title = ""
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
    if not original_title:
        original_title = main_title
    return main_title, original_title, cn_title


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


class VndbProvider:
    """VNDB API v2 元数据源实现。"""

    source = "vndb"

    def __init__(self, api_url: str = config.VNDB_API_URL, timeout: float = 10.0) -> None:
        self.api_url = api_url.rstrip("/")
        self.timeout = float(timeout)

    def search(self, name: str, limit: int = 15) -> list[MetadataHit]:
        query = str(name or "").strip()
        if not query:
            return []

        endpoint = f"{self.api_url}/vn"
        payload = {
            "filters": ["search", "=", query],
            "fields": "id, title, titles.lang, titles.title, image.url",
            "results": limit,
            "sort": "searchrank",
        }
        try:
            response = requests.post(endpoint, json=payload, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error("[VNDB] 搜索 '%s' 失败: %s", query, exc)
            return []

        hits: list[MetadataHit] = []
        for vn in data.get("results") or []:
            if not isinstance(vn, dict):
                continue
            vid = str(vn.get("id") or "").strip()
            if not vid:
                continue
            main_title, original_title, cn_title = _extract_titles(vn)
            cover_url = str((vn.get("image") or {}).get("url") or "").strip()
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

    def fetch(self, item_id: str) -> Optional[MetadataRecord]:
        vid = str(item_id or "").strip()
        if not vid:
            return None

        endpoint = f"{self.api_url}/vn"
        payload = {
            "filters": ["id", "=", vid],
            "fields": (
                "id, title, titles.lang, titles.title, titles.latin, "
                "released, languages, image.url, description, rating, "
                "votecount, developers.name, tags.name"
            ),
        }
        try:
            response = requests.post(endpoint, json=payload, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error("[VNDB] 拉取条目 '%s' 失败: %s", vid, exc)
            return None

        results = data.get("results") or []
        if not results or not isinstance(results[0], dict):
            logger.info("[VNDB] 未找到条目 '%s'", vid)
            return None

        vn = results[0]
        main_title, original_title, cn_title = _extract_titles(vn)
        raw_rating = vn.get("rating")
        rating = 0.0
        if isinstance(raw_rating, (int, float)) and not isinstance(raw_rating, bool):
            rating = round(float(raw_rating) / 10.0, 2) if raw_rating > 10 else float(raw_rating)

        return MetadataRecord(
            source=self.source,
            id=str(vn.get("id") or vid).strip(),
            title=main_title or original_title,
            original_title=original_title,
            cn_title=cn_title,
            description=str(vn.get("description") or ""),
            release_date=str(vn.get("released") or ""),
            rating=rating,
            developers=_extract_developers(vn),
            tags=_extract_tags(vn),
            cover_url=str((vn.get("image") or {}).get("url") or "").strip(),
        )

import logging
import re
from typing import Any, Optional
from urllib.parse import quote

import requests

from core.metadata.auto_match import TitleSearchError, TitleSearchResult
from core.metadata.detail import CharacterInfo, DetailImage, DetailTag, GameDetail, StaffInfo
from core.metadata.models import MetadataHit, MetadataRecord
from core.model.game_card import normalize_str_list

logger = logging.getLogger(__name__)

BANGUMI_BASE_URL = "https://api.bgm.tv"
BANGUMI_USER_AGENT = "linux-vn-manager/1.0 (https://github.com/)"
# 不包含日文长音符 ー (U+30FC)
_BANGUMI_NOISE_RE = re.compile(r"[-!！~〜～?？☆★♪]+")
_MULTI_SPACE_RE = re.compile(r"\s+")


def clean_bangumi_query(name: str) -> str:
    """将 Bangumi 搜索易失败的标点符号替换为空格并压缩空白，保留日文长音符 ー。"""
    raw = str(name or "").strip()
    if not raw:
        return ""
    cleaned = _MULTI_SPACE_RE.sub(" ", _BANGUMI_NOISE_RE.sub(" ", raw)).strip()
    return cleaned or raw


def _parse_infobox_developers(infobox: Any) -> list[str]:
    if not isinstance(infobox, list):
        return []
    names: list[str] = []
    for item in infobox:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        if "开发" not in key:
            continue
        val = item.get("value")
        if isinstance(val, str):
            names.append(val)
        elif isinstance(val, list):
            for entry in val:
                if isinstance(entry, dict) and entry.get("v"):
                    names.append(str(entry["v"]))
                elif isinstance(entry, str):
                    names.append(entry)
    return normalize_str_list(names)


def _get_with_retry(url: str, **kwargs: Any) -> requests.Response:
    """连接被中途断开时重试一次，超时不重试以免等待翻倍。"""
    try:
        return requests.get(url, **kwargs)
    except requests.Timeout:
        raise
    except requests.ConnectionError as exc:
        logger.info("[Bangumi] 连接中断，重试一次: %s", type(exc).__name__)
        return requests.get(url, **kwargs)


class BangumiProvider:
    """Bangumi (api.bgm.tv) 游戏元数据源实现。"""

    source = "bangumi"

    def __init__(
        self,
        token: str = "",
        base_url: str = BANGUMI_BASE_URL,
        timeout: float = 10.0,
    ) -> None:
        self.token = str(token or "").strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)

    def _headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": BANGUMI_USER_AGENT,
            "Accept": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _search_once(self, query: str, limit: int) -> list[MetadataHit]:
        url = f"{self.base_url}/search/subject/{quote(query, safe='')}"
        params = {
            "type": 4,
            "responseGroup": "small",
            "max_results": limit,
        }
        try:
            response = _get_with_retry(
                url,
                params=params,
                headers=self._headers(),
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error("[Bangumi] 搜索 '%s' 失败: %s", query, exc)
            return []

        items = data.get("list") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []

        hits: list[MetadataHit] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_id = item.get("id")
            if raw_id is None:
                continue
            sid = str(raw_id).strip()
            orig_name = str(item.get("name") or "").strip()
            cn_name = str(item.get("name_cn") or "").strip()
            images = item.get("images") or {}
            cover_url = str(
                images.get("large") or images.get("common") or images.get("medium") or ""
            ).strip()
            hits.append(
                MetadataHit(
                    source=self.source,
                    id=sid,
                    title=cn_name or orig_name or sid,
                    original_title=orig_name,
                    cn_title=cn_name,
                    cover_url=cover_url,
                )
            )
        return hits

    def search(self, name: str, limit: int = 15) -> list[MetadataHit]:
        raw_query = str(name or "").strip()
        if not raw_query:
            return []
        cleaned = clean_bangumi_query(raw_query)
        hits = self._search_once(cleaned, limit)
        if not hits and cleaned != raw_query:
            hits = self._search_once(raw_query, limit)
        return hits

    def _search_titles_once(self, query: str, limit: int) -> TitleSearchResult:
        url = f"{self.base_url}/search/subject/{quote(query, safe='')}"
        params = {
            "type": 4,
            "responseGroup": "small",
            "max_results": max(1, int(limit or 10)),
        }
        try:
            response = _get_with_retry(
                url,
                params=params,
                headers=self._headers(),
                timeout=min(self.timeout, 5.0),
            )
            if getattr(response, "status_code", None) == 429:
                logger.warning("[Bangumi] 标题查询触发限流 (429): %s", query)
                return TitleSearchResult(
                    results=[],
                    error=TitleSearchError.RATE_LIMITED,
                    message="Bangumi API rate limited (429)",
                )
            response.raise_for_status()
            data = response.json()
        except requests.HTTPError as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status == 429:
                logger.warning("[Bangumi] 标题查询触发限流 (429): %s", query)
                return TitleSearchResult(
                    results=[],
                    error=TitleSearchError.RATE_LIMITED,
                    message="Bangumi API rate limited (429)",
                )
            logger.warning("[Bangumi] 标题查询 HTTP 错误 (%s): %s", query, exc)
            return TitleSearchResult(
                results=[],
                error=TitleSearchError.NETWORK,
                message=str(exc),
            )
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning("[Bangumi] 标题查询网络/解析失败 (%s): %s", query, exc)
            return TitleSearchResult(
                results=[],
                error=TitleSearchError.NETWORK,
                message=str(exc),
            )

        raw_items = data.get("list") if isinstance(data, dict) else None
        results: list[dict[str, Any]] = []
        if isinstance(raw_items, list):
            for item in raw_items:
                if not isinstance(item, dict) or item.get("id") is None:
                    continue
                results.append(
                    {
                        "id": str(item.get("id")).strip(),
                        "name": str(item.get("name") or "").strip(),
                        "name_cn": str(item.get("name_cn") or "").strip(),
                    }
                )
        if not results:
            return TitleSearchResult(
                results=[],
                error=TitleSearchError.EMPTY,
                message="No results found",
            )
        return TitleSearchResult(results=results, error=TitleSearchError.NONE)

    def search_subject_titles(self, name: str, limit: int = 10) -> TitleSearchResult:
        """轻量查询 Bangumi 游戏标题列表（不下载封面），超时 5 秒并返回明确错误分类。"""
        raw_query = str(name or "").strip()
        if not raw_query:
            return TitleSearchResult(results=[], error=TitleSearchError.EMPTY, message="Empty query")
        cleaned = clean_bangumi_query(raw_query)
        res = self._search_titles_once(cleaned, limit)
        if res.error == TitleSearchError.EMPTY and cleaned != raw_query:
            return self._search_titles_once(raw_query, limit)
        return res

    def _fetch_characters(self, sid: str, *, nsfw: bool) -> list[CharacterInfo]:
        url = f"{self.base_url}/v0/subjects/{quote(sid, safe='')}/characters"
        try:
            response = _get_with_retry(url, headers=self._headers(), timeout=self.timeout)
            response.raise_for_status()
            raw_list = response.json()
        except Exception as exc:
            logger.warning("[Bangumi] 拉取条目 '%s' 角色失败: %s", sid, exc)
            return []
        if not isinstance(raw_list, list):
            return []

        characters: list[CharacterInfo] = []
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            images = item.get("images")
            img_url = ""
            thumb_url = ""
            if isinstance(images, dict):
                img_url = str(
                    images.get("large") or images.get("medium") or images.get("common") or ""
                ).strip()
                thumb_url = str(
                    images.get("medium") or images.get("grid") or images.get("small") or img_url
                ).strip()
            actors = item.get("actors") or []
            voice_actors: list[str] = []
            if isinstance(actors, list):
                for actor in actors:
                    if isinstance(actor, dict) and actor.get("name"):
                        va_name = str(actor.get("name")).strip()
                        # Bangumi 用“没有人”占位表示无配音
                        if va_name and va_name != "没有人" and va_name not in voice_actors:
                            voice_actors.append(va_name)
            characters.append(
                CharacterInfo(
                    source=self.source,
                    id=str(item.get("id") or "").strip(),
                    name=name,
                    original_name=name,
                    role=str(item.get("relation") or "").strip(),
                    voice_actors=voice_actors,
                    description=str(item.get("summary") or "").strip(),
                    image=DetailImage(
                        url=img_url,
                        thumbnail_url=thumb_url,
                        sensitive=nsfw,
                    )
                    if img_url
                    else DetailImage(),
                )
            )
        return characters

    def _fetch_persons(self, sid: str) -> list[StaffInfo]:
        url = f"{self.base_url}/v0/subjects/{quote(sid, safe='')}/persons"
        try:
            response = _get_with_retry(url, headers=self._headers(), timeout=self.timeout)
            response.raise_for_status()
            raw_list = response.json()
        except Exception as exc:
            logger.warning("[Bangumi] 拉取条目 '%s' 制作人员失败: %s", sid, exc)
            return []
        if not isinstance(raw_list, list):
            return []

        staff: list[StaffInfo] = []
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            staff.append(
                StaffInfo(
                    source=self.source,
                    id=str(item.get("id") or "").strip(),
                    name=name,
                    original_name=name,
                    role=str(item.get("relation") or "").strip(),
                )
            )
        return staff

    def fetch(self, item_id: str) -> Optional[MetadataRecord]:
        sid = str(item_id or "").strip()
        if not sid:
            return None

        url = f"{self.base_url}/v0/subjects/{quote(sid, safe='')}"
        try:
            response = _get_with_retry(url, headers=self._headers(), timeout=self.timeout)
            if response.status_code == 404:
                logger.info("[Bangumi] 未找到条目 '%s'", sid)
                return None
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error("[Bangumi] 拉取条目 '%s' 失败: %s", sid, exc)
            return None

        if not isinstance(data, dict) or data.get("id") is None:
            return None

        resolved_id = str(data.get("id") or sid).strip()
        orig_name = str(data.get("name") or "").strip()
        cn_name = str(data.get("name_cn") or "").strip()
        images = data.get("images")
        cover_url = ""
        if isinstance(images, dict):
            cover_url = str(
                images.get("large") or images.get("common") or images.get("medium") or ""
            ).strip()
        rating_info = data.get("rating")
        raw_score = rating_info.get("score") if isinstance(rating_info, dict) else 0.0
        try:
            rating = float(raw_score or 0.0) if not isinstance(raw_score, bool) else 0.0
        except (TypeError, ValueError):
            rating = 0.0

        nsfw = bool(data.get("nsfw") is True)
        description = str(data.get("summary") or "").strip()
        release_date = str(data.get("date") or "").strip()

        raw_tags = data.get("tags") or []
        tags = normalize_str_list(
            [t.get("name", "") for t in raw_tags if isinstance(t, dict) and t.get("name")]
        )
        detail_tags = [DetailTag(name=t, sensitive=nsfw) for t in tags]

        characters = self._fetch_characters(resolved_id, nsfw=nsfw)
        staff = self._fetch_persons(resolved_id)

        detail = GameDetail(
            descriptions={self.source: description} if description else {},
            ratings={self.source: rating} if rating > 0.0 else {},
            release_date=release_date,
            release_date_source=self.source if release_date else "",
            tags=detail_tags,
            tags_source=self.source if detail_tags else "",
            characters=characters,
            staff=staff,
        )

        return MetadataRecord(
            source=self.source,
            id=resolved_id,
            title=cn_name or orig_name,
            original_title=orig_name,
            cn_title=cn_name,
            description=description,
            release_date=release_date,
            rating=rating,
            developers=_parse_infobox_developers(data.get("infobox")),
            tags=tags,
            cover_url=cover_url,
            detail=detail,
        )

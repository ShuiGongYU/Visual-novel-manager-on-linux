import logging
from typing import Any, Optional
from urllib.parse import quote

import requests

from core.metadata.models import MetadataHit, MetadataRecord
from core.model.game_card import normalize_str_list

logger = logging.getLogger(__name__)

BANGUMI_BASE_URL = "https://api.bgm.tv"
BANGUMI_USER_AGENT = "linux-vn-manager/1.0 (https://github.com/)"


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

    def search(self, name: str, limit: int = 15) -> list[MetadataHit]:
        query = str(name or "").strip()
        if not query:
            return []

        url = f"{self.base_url}/search/subject/{quote(query, safe='')}"
        params = {
            "type": 4,
            "responseGroup": "small",
            "max_results": limit,
        }
        try:
            response = requests.get(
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

    def fetch(self, item_id: str) -> Optional[MetadataRecord]:
        sid = str(item_id or "").strip()
        if not sid:
            return None

        url = f"{self.base_url}/v0/subjects/{quote(sid, safe='')}"
        try:
            response = requests.get(url, headers=self._headers(), timeout=self.timeout)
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

        orig_name = str(data.get("name") or "").strip()
        cn_name = str(data.get("name_cn") or "").strip()
        images = data.get("images") or {}
        cover_url = str(
            images.get("large") or images.get("common") or images.get("medium") or ""
        ).strip()
        rating_info = data.get("rating") or {}
        raw_score = rating_info.get("score") if isinstance(rating_info, dict) else 0.0

        raw_tags = data.get("tags") or []
        tags = normalize_str_list(
            [t.get("name", "") for t in raw_tags if isinstance(t, dict) and t.get("name")]
        )

        return MetadataRecord(
            source=self.source,
            id=str(data.get("id") or sid).strip(),
            title=cn_name or orig_name,
            original_title=orig_name,
            cn_title=cn_name,
            description=str(data.get("summary") or ""),
            release_date=str(data.get("date") or ""),
            rating=float(raw_score or 0.0),
            developers=_parse_infobox_developers(data.get("infobox")),
            tags=tags,
            cover_url=cover_url,
        )

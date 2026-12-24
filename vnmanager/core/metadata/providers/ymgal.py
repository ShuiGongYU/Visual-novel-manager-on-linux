import logging
import threading
import time
from typing import Any, Optional

import requests

from core.metadata.detail import GameDetail
from core.metadata.models import MetadataHit, MetadataRecord

logger = logging.getLogger(__name__)

YMGAL_BASE_URL = "https://www.ymgal.games"
YMGAL_CLIENT_ID = "ymgal"
YMGAL_CLIENT_SECRET = "luna0327"
YMGAL_SCOPE = "public"
# 提前 60 秒刷新 token，避免临界过期
_TOKEN_REFRESH_MARGIN_SECONDS = 60.0


class YmgalProvider:
    """月幕 Galgame (www.ymgal.games) 元数据源实现。"""

    source = "ymgal"

    def __init__(self, base_url: str = YMGAL_BASE_URL, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self._lock = threading.Lock()
        self._access_token = ""
        self._token_expires_at = 0.0

    def _ensure_token(self, force_refresh: bool = False) -> str:
        with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._access_token
                and now < self._token_expires_at - _TOKEN_REFRESH_MARGIN_SECONDS
            ):
                return self._access_token

            token_url = f"{self.base_url}/oauth/token"
            params = {
                "grant_type": "client_credentials",
                "client_id": YMGAL_CLIENT_ID,
                "client_secret": YMGAL_CLIENT_SECRET,
                "scope": YMGAL_SCOPE,
            }
            response = requests.get(token_url, params=params, timeout=self.timeout)
            response.raise_for_status()
            payload = response.json()
            token = str(payload.get("access_token") or "").strip()
            if not token:
                raise ValueError("Ymgal OAuth response missing access_token")
            expires_in = float(payload.get("expires_in") or 3600)
            self._access_token = token
            self._token_expires_at = time.monotonic() + max(expires_in, 0.0)
            return token

    def _request_json(
        self,
        path: str,
        params: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        for attempt in range(2):
            token = self._ensure_token(force_refresh=(attempt > 0))
            headers = {
                "Authorization": f"Bearer {token}",
                "version": "1",
                "Accept": "application/json",
            }
            response = requests.get(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
            if response.status_code == 401 and attempt == 0:
                logger.info("[Ymgal] Token 返回 401，刷新后重试")
                continue
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict) and data.get("code") == 401 and attempt == 0:
                logger.info("[Ymgal] 业务返回 401，刷新 token 后重试")
                continue
            return data if isinstance(data, dict) else None
        return None

    def search(self, name: str, limit: int = 20) -> list[MetadataHit]:
        try:
            return self.search_or_raise(name, limit)
        except Exception as exc:
            logger.error("[Ymgal] 搜索 '%s' 失败: %s", name, exc)
            return []

    def search_or_raise(self, name: str, limit: int = 20) -> list[MetadataHit]:
        """同 search，但网络失败时抛出异常。"""
        query = str(name or "").strip()
        if not query:
            return []

        payload = self._request_json(
            "/open/archive/search-game",
            params={
                "keyword": query,
                "pageNum": 1,
                "pageSize": limit,
                "mode": "list",
            },
        )
        if not payload or not payload.get("success"):
            return []

        results = ((payload.get("data") or {}).get("result")) or []
        if not isinstance(results, list):
            return []

        hits: list[MetadataHit] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            gid = item.get("gid") or item.get("id")
            if not gid:
                continue
            orig_name = str(item.get("name") or "").strip()
            cn_name = str(item.get("chineseName") or "").strip()
            hits.append(
                MetadataHit(
                    source=self.source,
                    id=str(gid).strip(),
                    title=cn_name or orig_name or str(gid),
                    original_title=orig_name,
                    cn_title=cn_name,
                    cover_url=str(item.get("mainImg") or "").strip(),
                )
            )
        return hits

    def _fetch_developer_name(self, developer_id: Any) -> str:
        try:
            dev_id = int(developer_id)
        except (TypeError, ValueError):
            return ""
        if dev_id <= 0:
            return ""

        try:
            payload = self._request_json("/open/archive", params={"orgId": dev_id})
        except Exception as exc:
            logger.warning("[Ymgal] 查询开发商 %s 失败: %s", dev_id, exc)
            return ""

        if not payload or not payload.get("success"):
            return ""
        org = (payload.get("data") or {}).get("org")
        if not isinstance(org, dict):
            return ""
        return str(org.get("name") or "").strip()

    def fetch(self, item_id: str) -> Optional[MetadataRecord]:
        gid = str(item_id or "").strip()
        if not gid:
            return None

        try:
            payload = self._request_json("/open/archive", params={"gid": gid})
        except Exception as exc:
            logger.error("[Ymgal] 拉取条目 '%s' 失败: %s", gid, exc)
            return None

        if not payload or not payload.get("success"):
            logger.info("[Ymgal] 未找到条目 '%s'", gid)
            return None

        game = (payload.get("data") or {}).get("game")
        if not isinstance(game, dict):
            return None

        orig_name = str(game.get("name") or "").strip()
        cn_name = str(game.get("chineseName") or "").strip()
        resolved_id = str(game.get("gid") or game.get("id") or gid).strip()

        developers: list[str] = []
        dev_name = self._fetch_developer_name(game.get("developerId"))
        if dev_name:
            developers.append(dev_name)

        description = str(game.get("introduction") or "").strip()
        release_date = str(game.get("releaseDate") or "").strip()
        detail = GameDetail(
            descriptions={self.source: description} if description else {},
            release_date=release_date,
        )

        return MetadataRecord(
            source=self.source,
            id=resolved_id,
            title=cn_name or orig_name,
            original_title=orig_name,
            cn_title=cn_name,
            description=description,
            release_date=release_date,
            rating=0.0,
            developers=developers,
            tags=[],
            cover_url=str(game.get("mainImg") or "").strip(),
            detail=detail,
        )

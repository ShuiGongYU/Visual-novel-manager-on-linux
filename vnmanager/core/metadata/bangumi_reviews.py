from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from core import config
from core.http_retry import call_with_retry

logger = logging.getLogger(__name__)

REVIEWS_PAGE_SIZE = 10
REVIEWS_CACHE_TTL_SECONDS = 24 * 3600
ALLOWED_REVIEW_AVATAR_HOSTS: tuple[str, ...] = ("lain.bgm.tv", "bgm.tv", "bangumi.tv", "chii.in")


@dataclass
class ReviewsPage:
    """Bangumi 单页网友评论结果。"""

    items: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0
    status: str = "ok"  # ok | empty | error | login_required


def is_allowed_review_avatar_url(url: str) -> bool:
    """校验评论头像 URL 协议与 Bangumi 域名白名单。"""
    raw = str(url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in ALLOWED_REVIEW_AVATAR_HOSTS)


def format_review_timestamp(epoch_seconds: Any) -> str:
    """将秒级 Unix 时间戳转为本地 'yyyy-MM-dd HH:mm' 文本。"""
    if isinstance(epoch_seconds, bool) or epoch_seconds is None:
        return ""
    try:
        ts = float(epoch_seconds)
    except (TypeError, ValueError):
        return ""
    if ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return ""


def _parse_review_item(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    rid = raw.get("id")
    if rid is None:
        return None
    user = raw.get("user") if isinstance(raw.get("user"), dict) else {}
    avatar_obj = user.get("avatar") if isinstance(user.get("avatar"), dict) else {}
    avatar_url = str(avatar_obj.get("small") or avatar_obj.get("medium") or avatar_obj.get("large") or "").strip()
    if not is_allowed_review_avatar_url(avatar_url):
        avatar_url = ""

    raw_rate = raw.get("rate")
    try:
        rate = max(0, min(10, int(raw_rate or 0))) if not isinstance(raw_rate, bool) else 0
    except (TypeError, ValueError):
        rate = 0

    raw_ts = raw.get("updatedAt")
    try:
        updated_epoch = int(raw_ts) if raw_ts is not None and not isinstance(raw_ts, bool) else 0
    except (TypeError, ValueError):
        updated_epoch = 0

    return {
        "id": str(rid),
        "nickname": str(user.get("nickname") or "").strip(),
        "avatarUrl": avatar_url,
        "rate": rate,
        "text": str(raw.get("comment") or "").strip(),
        "updatedAtEpoch": updated_epoch,
    }


def fetch_bangumi_comments(
    subject_id: str,
    *,
    offset: int = 0,
    limit: int = REVIEWS_PAGE_SIZE,
    token: str = "",
    base_url: str = config.BANGUMI_NEXT_API_URL,
    user_agent: str = config.BANGUMI_USER_AGENT,
    timeout: float = 10.0,
) -> ReviewsPage:
    """请求 Bangumi next API 条目短评列表，异常或坏数据安全降级。"""
    sid = str(subject_id or "").strip()
    if not sid.isdigit():
        return ReviewsPage(status="error")

    clean_token = str(token or "").strip()
    headers = {
        "User-Agent": user_agent,
        "Accept": "application/json",
    }
    if clean_token:
        headers["Authorization"] = f"Bearer {clean_token}"

    url = f"{base_url.rstrip('/')}/subjects/{sid}/comments"
    params = {
        "limit": max(1, int(limit or REVIEWS_PAGE_SIZE)),
        "offset": max(0, int(offset or 0)),
    }
    try:
        response = call_with_retry(
            lambda: requests.get(url, params=params, headers=headers, timeout=float(timeout))
        )
        if getattr(response, "status_code", None) == 404:
            if not clean_token:
                return ReviewsPage(status="login_required")
            return ReviewsPage(status="error")
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        logger.warning("[Reviews] 拉取 Bangumi 条目 '%s' 评论失败: %s", sid, type(exc).__name__)
        return ReviewsPage(status="error")

    if not isinstance(payload, dict):
        return ReviewsPage(status="error")
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return ReviewsPage(status="error")

    items = [parsed for parsed in (_parse_review_item(entry) for entry in raw_items) if parsed is not None]
    raw_total = payload.get("total")
    try:
        total = max(len(items), int(raw_total)) if raw_total is not None and not isinstance(raw_total, bool) else len(items)
    except (TypeError, ValueError):
        total = len(items)

    return ReviewsPage(
        items=items,
        total=total,
        status="ok" if items else "empty",
    )


class ReviewsCacheStore:
    """按 Bangumi 条目 ID 缓存首页及已加载评论，TTL 24 小时。"""

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        *,
        ttl_seconds: float = REVIEWS_CACHE_TTL_SECONDS,
        clock_fn=time.time,
    ) -> None:
        self._base_dir = Path(base_dir) if base_dir is not None else None
        self._ttl_seconds = max(0.0, float(ttl_seconds))
        self._clock = clock_fn

    @property
    def base_dir(self) -> Path:
        return self._base_dir if self._base_dir is not None else config.REVIEWS_CACHE_DIR

    @staticmethod
    def is_valid_subject_id(subject_id: str) -> bool:
        return isinstance(subject_id, str) and subject_id.isdigit()

    def _path_for(self, subject_id: str) -> Optional[Path]:
        if not self.is_valid_subject_id(subject_id):
            return None
        return self.base_dir / f"{subject_id}.json"

    def load(self, subject_id: str) -> Optional[ReviewsPage]:
        path = self._path_for(subject_id)
        if path is None or not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        fetched_at = raw.get("fetched_at")
        if not isinstance(fetched_at, (int, float)) or isinstance(fetched_at, bool):
            return None
        if self._clock() - float(fetched_at) > self._ttl_seconds:
            return None
        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            return None
        items = [item for item in raw_items if isinstance(item, dict) and item.get("id") is not None]
        try:
            total = max(len(items), int(raw.get("total", len(items))))
        except (TypeError, ValueError):
            total = len(items)
        return ReviewsPage(items=items, total=total, status="ok" if items else "empty")

    def save(self, subject_id: str, page: ReviewsPage) -> None:
        if not self.is_valid_subject_id(subject_id):
            return
        if page.status not in ("ok", "empty"):
            return
        target_dir = self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"{subject_id}.json"
        payload = json.dumps(
            {
                "fetched_at": self._clock(),
                "total": int(page.total),
                "items": page.items,
            },
            ensure_ascii=False,
        )
        fd, tmp_name = tempfile.mkstemp(prefix=f".{subject_id}.", suffix=".tmp", dir=str(target_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

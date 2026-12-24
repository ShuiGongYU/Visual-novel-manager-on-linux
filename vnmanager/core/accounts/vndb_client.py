from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Optional

import requests

from core import config
from core.accounts.errors import AccountError, AccountErrorKind

logger = logging.getLogger(__name__)

VNDB_REQUIRED_PERMISSIONS = ("listread", "listwrite")
# 官网仅 1-4（Playing/Finished/Stalled/Dropped）互斥；Wishlist(5) 和 Blacklist(6) 独立
VNDB_MUTUAL_STATUS_LABEL_IDS = frozenset({1, 2, 3, 4})
VNDB_STATUS_LABEL_IDS = frozenset({1, 2, 3, 4, 5, 6})


def normalize_vndb_id(raw_id: str) -> str:
    text = str(raw_id or "").strip()
    if not text:
        return ""
    if text.startswith(("v", "V")) and text[1:].isdigit():
        return f"v{text[1:]}"
    if text.isdigit():
        return f"v{text}"
    return text


@dataclass(frozen=True)
class VndbAuthInfo:
    user_id: str
    username: str
    permissions: tuple[str, ...]

    @property
    def missing_permissions(self) -> tuple[str, ...]:
        granted = set(self.permissions)
        return tuple(p for p in VNDB_REQUIRED_PERMISSIONS if p not in granted)


@dataclass(frozen=True)
class VndbListEntry:
    exists: bool
    vote: int = 0
    label_ids: tuple[int, ...] = ()
    notes: str = ""

    @property
    def status_label_ids(self) -> tuple[int, ...]:
        return tuple(lid for lid in self.label_ids if lid in VNDB_STATUS_LABEL_IDS)


class VndbAccountClient:
    """VNDB Kana API 账号与用户列表客户端（纯 Python，不依赖 Qt）。"""

    def __init__(
        self,
        token: str,
        *,
        api_url: str = config.VNDB_API_URL,
        timeout: float = 10.0,
        session: Any = None,
    ) -> None:
        self._token = str(token or "").strip()
        self.api_url = api_url.rstrip("/")
        self.timeout = float(timeout)
        self._session = session or requests

    def _require_token(self) -> str:
        if not self._token:
            raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "VNDB token is not configured.")
        return self._token

    def _headers(self) -> dict[str, str]:
        token = self._require_token()
        return {
            "Authorization": f"token {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, *, json_body: Optional[dict[str, Any]] = None) -> Any:
        url = f"{self.api_url}{path}"
        token = self._require_token()
        try:
            response = self._session.request(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"VNDB request failed: {exc}",
                secrets=(token,),
            ) from None

        status = int(getattr(response, "status_code", 0) or 0)
        if status == 401:
            raise AccountError(
                AccountErrorKind.INVALID_TOKEN,
                "VNDB token is invalid or revoked.",
                status_code=status,
                secrets=(token,),
            )
        if status == 403:
            raise AccountError(
                AccountErrorKind.INSUFFICIENT_PERMISSION,
                "VNDB token lacks required permissions.",
                status_code=status,
                secrets=(token,),
            )
        if status == 429:
            raise AccountError(
                AccountErrorKind.RATE_LIMITED,
                "VNDB API rate limit reached.",
                status_code=status,
                secrets=(token,),
            )
        if status >= 400:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"VNDB API returned HTTP {status}.",
                status_code=status,
                secrets=(token,),
            )
        if status == 204 or not getattr(response, "text", ""):
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Invalid JSON from VNDB: {exc}",
                status_code=status,
                secrets=(token,),
            ) from None

    def get_auth_info(self, *, require_permissions: bool = True) -> VndbAuthInfo:
        data = self._request("GET", "/authinfo")
        if not isinstance(data, dict):
            raise AccountError(AccountErrorKind.NETWORK, "Unexpected VNDB authinfo response.")
        perms_raw = data.get("permissions") or []
        permissions = tuple(str(p).strip() for p in perms_raw if str(p).strip())
        info = VndbAuthInfo(
            user_id=str(data.get("id") or "").strip(),
            username=str(data.get("username") or "").strip(),
            permissions=permissions,
        )
        if require_permissions and info.missing_permissions:
            raise AccountError(
                AccountErrorKind.INSUFFICIENT_PERMISSION,
                f"VNDB token is missing permissions: {', '.join(info.missing_permissions)}",
                missing_permissions=info.missing_permissions,
            )
        return info

    @staticmethod
    def _parse_ulist_entry(item: dict[str, Any]) -> VndbListEntry:
        raw_vote = item.get("vote")
        vote = int(raw_vote) if isinstance(raw_vote, (int, float)) and not isinstance(raw_vote, bool) else 0
        raw_labels = item.get("labels") or []
        label_ids: list[int] = []
        if isinstance(raw_labels, list):
            for entry in raw_labels:
                if isinstance(entry, dict) and isinstance(entry.get("id"), int):
                    label_ids.append(entry["id"])
                elif isinstance(entry, int):
                    label_ids.append(entry)
        return VndbListEntry(
            exists=True,
            vote=max(0, vote),
            label_ids=tuple(sorted(set(label_ids))),
            notes=str(item.get("notes") or ""),
        )

    def get_ulist_entry(self, vn_id: str, *, user_id: str = "") -> VndbListEntry:
        vid = normalize_vndb_id(vn_id)
        if not vid:
            raise AccountError(AccountErrorKind.NO_ID, "Missing VNDB ID.")
        payload: dict[str, Any] = {
            "filters": ["id", "=", vid],
            "fields": "vote, notes, labels.id",
        }
        if str(user_id or "").strip():
            payload["user"] = str(user_id).strip()
        data = self._request("POST", "/ulist", json_body=payload)
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or not results:
            return VndbListEntry(exists=False)
        item = results[0] if isinstance(results[0], dict) else {}
        return self._parse_ulist_entry(item)

    def list_ulist_entries(self, *, user_id: str = "", page_size: int = 100) -> dict[str, VndbListEntry]:
        """分页读取当前用户的全部 VNDB 列表条目；任意一页异常直接报错，避免把缺页当成未收藏。"""
        limit = max(1, min(100, int(page_size or 100)))
        entries: dict[str, VndbListEntry] = {}
        page = 1
        max_pages = 200
        clean_user = str(user_id or "").strip()

        while page <= max_pages:
            payload: dict[str, Any] = {
                "fields": "id, vote, notes, labels.id",
                "results": limit,
                "page": page,
            }
            if clean_user:
                payload["user"] = clean_user
            data = self._request("POST", "/ulist", json_body=payload)
            if not isinstance(data, dict):
                raise AccountError(AccountErrorKind.NETWORK, "Unexpected VNDB ulist response.")
            results = data.get("results")
            if not isinstance(results, list):
                raise AccountError(AccountErrorKind.NETWORK, "Invalid VNDB ulist results.")
            for raw in results:
                if not isinstance(raw, dict):
                    continue
                vid = normalize_vndb_id(str(raw.get("id") or ""))
                if not vid:
                    continue
                entries[vid] = self._parse_ulist_entry(raw)
            if not data.get("more"):
                return entries
            if not results:
                raise AccountError(AccountErrorKind.NETWORK, "Incomplete VNDB ulist pagination.")
            page += 1

        raise AccountError(AccountErrorKind.NETWORK, "VNDB ulist pagination exceeded limit.")

    def patch_ulist_entry(
        self,
        vn_id: str,
        *,
        existing_label_ids: Optional[tuple[int, ...] | list[int]] = None,
        status_label_id: Optional[int] = None,
        vote: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> None:
        """PATCH 更新单个 VNDB 列表条目；仅替换互斥状态标签 1-4，不动 Wishlist(5)/Blacklist(6) 与自定义标签。"""
        vid = normalize_vndb_id(vn_id)
        if not vid:
            raise AccountError(AccountErrorKind.NO_ID, "Missing VNDB ID.")
        payload: dict[str, Any] = {}
        if status_label_id is not None:
            target = int(status_label_id)
            if target not in VNDB_MUTUAL_STATUS_LABEL_IDS:
                raise ValueError(f"Invalid VNDB mutual status label id: {target}")
            payload["labels_set"] = [target]
            if existing_label_ids is not None:
                unset = sorted(
                    {
                        int(lid)
                        for lid in existing_label_ids
                        if int(lid) in VNDB_MUTUAL_STATUS_LABEL_IDS and int(lid) != target
                    }
                )
                if unset:
                    payload["labels_unset"] = unset
        if vote is not None:
            payload["vote"] = int(vote)
        if notes is not None:
            payload["notes"] = str(notes)
        if not payload:
            return
        self._request("PATCH", f"/ulist/{vid}", json_body=payload)

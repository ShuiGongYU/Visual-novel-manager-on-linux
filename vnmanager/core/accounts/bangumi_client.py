from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Optional
from urllib.parse import quote, urlencode

import requests

from core import config
from core.accounts.errors import AccountError, AccountErrorKind
from core.http_retry import call_with_retry

# Bangumi 登录与用户资料接口偏慢，单独放宽读取超时
_LOGIN_READ_TIMEOUT_SECONDS = 30.0
_PROFILE_READ_TIMEOUT_SECONDS = 60.0


def normalize_bangumi_id(raw_id: str) -> str:
    text = str(raw_id or "").strip()
    if not text:
        return ""
    if text.isdigit():
        return text
    return text


def build_bangumi_authorize_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    *,
    authorize_url: str = config.BANGUMI_OAUTH_AUTHORIZE_URL,
) -> str:
    """构造 Bangumi OAuth 授权地址。"""
    params = urlencode(
        {
            "client_id": str(client_id or "").strip(),
            "response_type": "code",
            "redirect_uri": str(redirect_uri or "").strip(),
            "state": str(state or "").strip(),
        }
    )
    return f"{authorize_url}?{params}"


@dataclass(frozen=True)
class BangumiTokenBundle:
    access_token: str
    refresh_token: str
    expires_at: int
    user_id: str = ""

    def __repr__(self) -> str:
        return f"BangumiTokenBundle(user_id={self.user_id!r}, expires_at={self.expires_at})"


@dataclass(frozen=True)
class BangumiUserInfo:
    user_id: str
    username: str
    nickname: str = ""
    avatar_url: str = ""


@dataclass(frozen=True)
class BangumiCollection:
    exists: bool
    collection_type: int = 0
    rate: int = 0
    comment: str = ""
    private: bool = False


class BangumiAccountClient:
    """Bangumi OAuth 与用户收藏客户端（纯 Python，不依赖 Qt）。"""

    def __init__(
        self,
        token: str = "",
        *,
        api_url: str = config.BANGUMI_API_URL,
        next_api_url: str = config.BANGUMI_NEXT_API_URL,
        token_url: str = config.BANGUMI_OAUTH_TOKEN_URL,
        user_agent: str = config.BANGUMI_USER_AGENT,
        timeout: float = 10.0,
        session: Any = None,
    ) -> None:
        self._token = str(token or "").strip()
        self.api_url = api_url.rstrip("/")
        self.next_api_url = next_api_url.rstrip("/")
        self.token_url = token_url
        self.user_agent = user_agent
        self.timeout = float(timeout)
        self._login_timeout = (self.timeout, max(self.timeout, _LOGIN_READ_TIMEOUT_SECONDS))
        self._profile_timeout = (self.timeout, max(self.timeout, _PROFILE_READ_TIMEOUT_SECONDS))
        self._session = session or requests

    def _base_headers(self, *, with_auth: bool = False) -> dict[str, str]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        if with_auth:
            if not self._token:
                raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "Bangumi token is not configured.")
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _raise_for_status(
        self,
        status: int,
        *,
        secrets: tuple[str, ...] = (),
        context: str = "Bangumi API",
    ) -> None:
        if status == 401:
            raise AccountError(
                AccountErrorKind.INVALID_TOKEN,
                f"{context} rejected the token.",
                status_code=status,
                secrets=secrets,
            )
        if status == 403:
            raise AccountError(
                AccountErrorKind.INSUFFICIENT_PERMISSION,
                f"{context} denied access.",
                status_code=status,
                secrets=secrets,
            )
        if status == 429:
            raise AccountError(
                AccountErrorKind.RATE_LIMITED,
                f"{context} rate limit reached.",
                status_code=status,
                secrets=secrets,
            )
        if status >= 400:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"{context} returned HTTP {status}.",
                status_code=status,
                secrets=secrets,
            )

    def _parse_token_response(
        self,
        response: Any,
        *,
        secrets: tuple[str, ...],
        fallback_refresh_token: str = "",
        now: Optional[float] = None,
    ) -> BangumiTokenBundle:
        status = int(getattr(response, "status_code", 0) or 0)
        if status in (400, 401):
            raise AccountError(
                AccountErrorKind.INVALID_TOKEN,
                "Bangumi OAuth token request failed.",
                status_code=status,
                secrets=secrets,
            )
        self._raise_for_status(status, secrets=secrets, context="Bangumi OAuth")
        try:
            data = response.json()
        except ValueError as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Invalid JSON from Bangumi OAuth: {exc}",
                status_code=status,
                secrets=secrets,
            ) from None
        if not isinstance(data, dict):
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "Unexpected Bangumi OAuth response.")
        access_token = str(data.get("access_token") or "").strip()
        if not access_token:
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "Bangumi OAuth response missing access token.")
        refresh_token = str(data.get("refresh_token") or fallback_refresh_token or "").strip()
        raw_expires = data.get("expires_in", 0)
        try:
            expires_in = max(0, int(raw_expires or 0))
        except (TypeError, ValueError):
            expires_in = 0
        current = int(time.time() if now is None else now)
        return BangumiTokenBundle(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=current + expires_in if expires_in > 0 else 0,
            user_id=str(data.get("user_id") or "").strip(),
        )

    def exchange_code(
        self,
        *,
        client_id: str,
        client_secret: str,
        code: str,
        redirect_uri: str,
        now: Optional[float] = None,
    ) -> BangumiTokenBundle:
        secrets = (str(client_secret or ""), str(code or ""))
        payload = {
            "grant_type": "authorization_code",
            "client_id": str(client_id or "").strip(),
            "client_secret": str(client_secret or "").strip(),
            "code": str(code or "").strip(),
            "redirect_uri": str(redirect_uri or "").strip(),
        }
        try:
            # 授权码只能用一次，读取超时时可能已被消费，只在连接失败时重试
            response = call_with_retry(
                lambda: self._session.post(
                    self.token_url,
                    data=payload,
                    headers={"User-Agent": self.user_agent, "Accept": "application/json"},
                    timeout=self._login_timeout,
                ),
                retry_on=(requests.ConnectionError,),
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Bangumi token exchange failed: {exc}",
                secrets=secrets,
            ) from None
        return self._parse_token_response(response, secrets=secrets, now=now)

    def refresh_access_token(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        redirect_uri: str,
        now: Optional[float] = None,
    ) -> BangumiTokenBundle:
        clean_refresh = str(refresh_token or "").strip()
        if not clean_refresh:
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "Missing Bangumi refresh token.")
        secrets = (str(client_secret or ""), clean_refresh)
        payload = {
            "grant_type": "refresh_token",
            "client_id": str(client_id or "").strip(),
            "client_secret": str(client_secret or "").strip(),
            "refresh_token": clean_refresh,
            "redirect_uri": str(redirect_uri or "").strip(),
        }
        try:
            response = self._session.post(
                self.token_url,
                data=payload,
                headers={"User-Agent": self.user_agent, "Accept": "application/json"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Bangumi token refresh failed: {exc}",
                secrets=secrets,
            ) from None
        return self._parse_token_response(
            response,
            secrets=secrets,
            fallback_refresh_token=clean_refresh,
            now=now,
        )

    def get_me(self) -> BangumiUserInfo:
        token = self._token
        headers = self._base_headers(with_auth=True)
        try:
            response = call_with_retry(
                lambda: self._session.get(f"{self.api_url}/v0/me", headers=headers, timeout=self._profile_timeout),
                retry_on=(requests.ConnectionError,),
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Bangumi /v0/me failed: {exc}",
                secrets=(token,),
            ) from None
        status = int(getattr(response, "status_code", 0) or 0)
        self._raise_for_status(status, secrets=(token,))
        try:
            data = response.json()
        except ValueError as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Invalid JSON from Bangumi /v0/me: {exc}",
                status_code=status,
                secrets=(token,),
            ) from None
        if not isinstance(data, dict):
            raise AccountError(AccountErrorKind.NETWORK, "Unexpected Bangumi /v0/me response.")
        avatar = data.get("avatar") or {}
        avatar_url = ""
        if isinstance(avatar, dict):
            avatar_url = str(avatar.get("large") or avatar.get("medium") or avatar.get("small") or "").strip()
        return BangumiUserInfo(
            user_id=str(data.get("id") or "").strip(),
            username=str(data.get("username") or "").strip(),
            nickname=str(data.get("nickname") or "").strip(),
            avatar_url=avatar_url,
        )

    @staticmethod
    def _parse_interest(interest: dict[str, Any]) -> BangumiCollection:
        raw_rate = interest.get("rate", 0)
        rate = int(raw_rate) if isinstance(raw_rate, (int, float)) and not isinstance(raw_rate, bool) else 0
        raw_type = interest.get("type", 0)
        ctype = int(raw_type) if isinstance(raw_type, (int, float)) and not isinstance(raw_type, bool) else 0
        # 旧短评的换行可能是 \r 或 \r\n
        comment = str(interest.get("comment") or "").replace("\r\n", "\n").replace("\r", "\n")
        return BangumiCollection(
            exists=True,
            collection_type=ctype,
            rate=max(0, min(10, rate)),
            comment=comment,
            private=bool(interest.get("private", False)),
        )

    def get_collection(self, subject_id: str) -> BangumiCollection:
        """读取当前账号对条目的收藏；v0 收藏接口经常 504，改走 next API。"""
        sid = normalize_bangumi_id(subject_id)
        if not sid:
            raise AccountError(AccountErrorKind.NO_ID, "Missing Bangumi subject ID.")
        token = self._token
        headers = self._base_headers(with_auth=True)
        url = f"{self.next_api_url}/subjects/{quote(sid, safe='')}"
        try:
            response = call_with_retry(
                lambda: self._session.get(url, headers=headers, timeout=self.timeout)
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Bangumi collection read failed: {exc}",
                secrets=(token,),
            ) from None
        status = int(getattr(response, "status_code", 0) or 0)
        self._raise_for_status(status, secrets=(token,))
        try:
            data = response.json()
        except ValueError as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Invalid JSON from Bangumi collection: {exc}",
                status_code=status,
                secrets=(token,),
            ) from None
        # 响应异常不能当成未收藏，否则会误建收藏
        if not isinstance(data, dict) or not data.get("id"):
            raise AccountError(
                AccountErrorKind.NETWORK, "Unexpected Bangumi subject response.", status_code=status
            )
        interest = data.get("interest")
        if not isinstance(interest, dict):
            return BangumiCollection(exists=False)
        return self._parse_interest(interest)

    def list_collections(self, *, subject_type: int = 4, limit: int = 100) -> dict[str, BangumiCollection]:
        """分页读取当前用户的全部 Bangumi 收藏；任意一页异常直接报错，避免把缺页当成未收藏。"""
        page_limit = max(1, min(100, int(limit or 100)))
        token = self._token
        headers = self._base_headers(with_auth=True)
        collections: dict[str, BangumiCollection] = {}
        offset = 0
        total: Optional[int] = None
        max_pages = 200

        for _ in range(max_pages):
            url = (
                f"{self.next_api_url}/collections/subjects"
                f"?subjectType={int(subject_type)}&limit={page_limit}&offset={offset}"
            )
            try:
                response = call_with_retry(
                    lambda u=url: self._session.get(u, headers=headers, timeout=self.timeout)
                )
            except requests.RequestException as exc:
                raise AccountError(
                    AccountErrorKind.NETWORK,
                    f"Bangumi collections read failed: {exc}",
                    secrets=(token,),
                ) from None
            status = int(getattr(response, "status_code", 0) or 0)
            self._raise_for_status(status, secrets=(token,))
            try:
                payload = response.json()
            except ValueError as exc:
                raise AccountError(
                    AccountErrorKind.NETWORK,
                    f"Invalid JSON from Bangumi collections: {exc}",
                    status_code=status,
                    secrets=(token,),
                ) from None
            if not isinstance(payload, dict):
                raise AccountError(
                    AccountErrorKind.NETWORK, "Unexpected Bangumi collections response.", status_code=status
                )
            rows = payload.get("data")
            raw_total = payload.get("total")
            if not isinstance(rows, list) or not isinstance(raw_total, int) or isinstance(raw_total, bool) or raw_total < 0:
                raise AccountError(
                    AccountErrorKind.NETWORK, "Invalid Bangumi collections pagination.", status_code=status
                )
            total = raw_total if total is None else max(total, raw_total)
            for item in rows:
                if not isinstance(item, dict):
                    continue
                sid = normalize_bangumi_id(str(item.get("id") or ""))
                interest = item.get("interest")
                if not sid or not isinstance(interest, dict):
                    continue
                collections[sid] = self._parse_interest(interest)
            offset += len(rows)
            if offset >= total:
                return collections
            if not rows:
                raise AccountError(
                    AccountErrorKind.NETWORK, "Incomplete Bangumi collections pagination.", status_code=status
                )

        raise AccountError(AccountErrorKind.NETWORK, "Bangumi collections pagination exceeded limit.")

    def upsert_collection(
        self,
        subject_id: str,
        *,
        collection_type: Optional[int] = None,
        rate: Optional[int] = None,
        comment: Optional[str] = None,
        private: Optional[bool] = None,
    ) -> None:
        """新增或修改收藏，仅提交传入的字段；新增时必须带收藏类型。"""
        sid = normalize_bangumi_id(subject_id)
        if not sid:
            raise AccountError(AccountErrorKind.NO_ID, "Missing Bangumi subject ID.")
        payload: dict[str, Any] = {}
        if collection_type is not None:
            payload["type"] = int(collection_type)
        if rate is not None:
            payload["rate"] = int(rate)
        if comment is not None:
            payload["comment"] = str(comment)
        if private is not None:
            payload["private"] = bool(private)
        if not payload:
            return
        token = self._token
        headers = self._base_headers(with_auth=True)
        url = f"{self.next_api_url}/collections/subjects/{quote(sid, safe='')}"
        try:
            # PUT 提交的是最终值，重复发送结果不变
            response = call_with_retry(
                lambda: self._session.request("PUT", url, headers=headers, json=payload, timeout=self.timeout)
            )
        except requests.RequestException as exc:
            raise AccountError(
                AccountErrorKind.NETWORK,
                f"Bangumi collection write failed: {exc}",
                secrets=(token,),
            ) from None
        self._raise_for_status(int(getattr(response, "status_code", 0) or 0), secrets=(token,))

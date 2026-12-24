from __future__ import annotations

import logging
from pathlib import Path
import threading
import time
from typing import Callable, Optional
from urllib.parse import urlsplit

import requests

from core import config
from core.accounts.bangumi_client import BangumiAccountClient, BangumiTokenBundle, BangumiUserInfo
from core.accounts.credentials import (
    ACCOUNTS_STORAGE_LOCK,
    BangumiAccountState,
    VndbAccountState,
    clear_bangumi_oauth_account,
    clear_vndb_account,
    is_bangumi_oauth_available,
    load_bangumi_account,
    load_bangumi_app_credentials,
    load_vndb_account,
    mark_bangumi_reauth_required,
    save_bangumi_oauth_account,
    save_bangumi_profile,
    save_vndb_account,
)
from core.accounts.errors import AccountError, AccountErrorKind
from core.accounts.vndb_client import VndbAccountClient, VndbAuthInfo
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

_ALLOWED_AVATAR_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MAX_AVATAR_BYTES = 5 * 1024 * 1024


def _avatar_suffix(url: str, content_type: str) -> str:
    ct = str(content_type or "").lower()
    if "png" in ct:
        return ".png"
    if "webp" in ct:
        return ".webp"
    if "gif" in ct:
        return ".gif"
    if "jpeg" in ct or "jpg" in ct:
        return ".jpg"
    ext = Path(urlsplit(url).path).suffix.lower()
    return ext if ext in _ALLOWED_AVATAR_EXTS else ".png"


class AccountsService:
    """管理 VNDB 与 Bangumi 账号凭据、头像缓存及线程安全的 Token 自动续期。"""

    _bangumi_refresh_lock = threading.Lock()

    def __init__(
        self,
        *,
        settings: Optional[SettingsManager] = None,
        avatar_dir: Optional[Path] = None,
        vndb_client_factory: Callable[[str], VndbAccountClient] = VndbAccountClient,
        bangumi_client_factory: Callable[[str], BangumiAccountClient] = BangumiAccountClient,
        avatar_fetcher: Optional[Callable[[str, str], str]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._settings_override = settings
        self._avatar_dir = Path(avatar_dir) if avatar_dir is not None else config.ACCOUNTS_AVATAR_DIR
        self._vndb_client_factory = vndb_client_factory
        self._bangumi_client_factory = bangumi_client_factory
        self._avatar_fetcher = avatar_fetcher
        self._clock = clock

    @property
    def _settings(self) -> SettingsManager:
        return self._settings_override if self._settings_override is not None else SettingsManager()

    def vndb_state(self) -> VndbAccountState:
        return load_vndb_account(self._settings)

    def bangumi_state(self) -> BangumiAccountState:
        return load_bangumi_account(self._settings)

    def bangumi_oauth_available(self) -> bool:
        return is_bangumi_oauth_available()

    def _delete_avatar_file(self, path_str: str) -> None:
        if not path_str:
            return
        try:
            target = Path(path_str)
            if target.is_file():
                target.unlink()
        except OSError:
            logger.debug("清理账号头像失败")

    def download_avatar(self, platform: str, url: str) -> str:
        clean_url = str(url or "").strip()
        if not clean_url or not clean_url.startswith(("https://", "http://")):
            return ""
        if self._avatar_fetcher is not None:
            return str(self._avatar_fetcher(platform, clean_url) or "")
        try:
            response = requests.get(
                clean_url,
                headers={"User-Agent": config.BANGUMI_USER_AGENT},
                timeout=10,
                stream=True,
            )
            if response.status_code >= 400:
                logger.warning("下载 %s 头像失败: HTTP %s", platform, response.status_code)
                return ""
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > _MAX_AVATAR_BYTES:
                    return ""
                chunks.append(chunk)
            if not chunks:
                return ""
            self._avatar_dir.mkdir(parents=True, exist_ok=True)
            ext = _avatar_suffix(clean_url, response.headers.get("Content-Type", ""))
            for old in self._avatar_dir.glob(f"{platform}.*"):
                try:
                    old.unlink()
                except OSError:
                    pass
            target = self._avatar_dir / f"{platform}{ext}"
            target.write_bytes(b"".join(chunks))
            return str(target)
        except Exception as exc:
            logger.warning("下载 %s 头像失败: %s", platform, type(exc).__name__)
            return ""

    def verify_vndb_token(self, token: str) -> VndbAuthInfo:
        clean_token = str(token or "").strip()
        if not clean_token:
            raise AccountError(AccountErrorKind.INVALID_TOKEN, "VNDB token cannot be empty.")
        return self._vndb_client_factory(clean_token).get_auth_info(require_permissions=True)

    def save_vndb_login(self, token: str, info: VndbAuthInfo) -> None:
        save_vndb_account(
            self._settings,
            token=token,
            user_id=info.user_id,
            username=info.username,
            avatar_path="",
        )

    def verify_and_save_vndb_token(self, token: str) -> VndbAuthInfo:
        info = self.verify_vndb_token(token)
        self.save_vndb_login(token, info)
        return info

    def logout_vndb(self) -> None:
        old_avatar = clear_vndb_account(self._settings)
        self._delete_avatar_file(old_avatar)

    def complete_bangumi_oauth(self, bundle: BangumiTokenBundle) -> None:
        save_bangumi_oauth_account(
            self._settings,
            access_token=bundle.access_token,
            refresh_token=bundle.refresh_token,
            expires_at=bundle.expires_at,
            user_id=bundle.user_id,
            username="",
            nickname="",
            avatar_path="",
            reauth_required=False,
        )

    def needs_bangumi_profile(self) -> bool:
        state = self.bangumi_state()
        if not state.oauth_logged_in or state.reauth_required:
            return False
        return not state.username or not state.avatar_path

    def fetch_and_save_bangumi_profile(self) -> tuple[bool, BangumiUserInfo]:
        state = self.bangumi_state()
        if not state.oauth_logged_in:
            raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "Bangumi account is not signed in.")
        token = self.ensure_bangumi_token()
        info = self._bangumi_client_factory(token).get_me()
        saved = save_bangumi_profile(
            self._settings,
            expected_access_token=token,
            user_id=info.user_id,
            username=info.username,
            nickname=info.nickname,
        )
        return saved, info

    def fetch_and_save_bangumi_avatar(self, user_info: BangumiUserInfo) -> bool:
        state = self.bangumi_state()
        if not state.oauth_logged_in:
            return False
        if not str(user_info.avatar_url or "").strip():
            return False
        avatar_path = self.download_avatar("bangumi", user_info.avatar_url)
        if not avatar_path:
            raise AccountError(AccountErrorKind.NETWORK, "Failed to download Bangumi avatar.")
        saved = save_bangumi_profile(
            self._settings,
            expected_access_token=state.access_token,
            user_id=user_info.user_id,
            avatar_path=avatar_path,
        )
        if not saved and not self.bangumi_state().oauth_logged_in:
            self._delete_avatar_file(avatar_path)
        return saved

    def logout_bangumi(self) -> None:
        old_avatar = clear_bangumi_oauth_account(self._settings)
        self._delete_avatar_file(old_avatar)

    def ensure_bangumi_token(self, *, force_refresh: bool = False) -> str:
        """返回当前可用 Bangumi Token；OAuth 快过期时加锁自动续期并防退出竞态。"""
        state = self.bangumi_state()
        if not state.oauth_logged_in:
            if state.manual_token:
                return state.manual_token
            raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "Bangumi account is not signed in.")

        if not force_refresh and not state.needs_refresh(now=self._clock()):
            return state.access_token

        with AccountsService._bangumi_refresh_lock:
            state = self.bangumi_state()
            if not state.oauth_logged_in:
                if state.manual_token:
                    return state.manual_token
                raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "Bangumi account is not signed in.")
            if not force_refresh and not state.needs_refresh(now=self._clock()):
                return state.access_token

            expected_refresh = state.refresh_token
            creds = load_bangumi_app_credentials()
            if not creds.is_available or not expected_refresh:
                mark_bangumi_reauth_required(
                    self._settings,
                    True,
                    expected_refresh_token=expected_refresh,
                )
                raise AccountError(
                    AccountErrorKind.INVALID_TOKEN,
                    "Bangumi session expired. Please sign in again.",
                )

            client = self._bangumi_client_factory("")
            try:
                bundle = client.refresh_access_token(
                    client_id=creds.client_id,
                    client_secret=creds.client_secret,
                    refresh_token=expected_refresh,
                    redirect_uri=config.BANGUMI_OAUTH_REDIRECT_URI,
                    now=self._clock(),
                )
            except AccountError as exc:
                if exc.kind in (AccountErrorKind.INVALID_TOKEN, AccountErrorKind.INSUFFICIENT_PERMISSION):
                    mark_bangumi_reauth_required(
                        self._settings,
                        True,
                        expected_refresh_token=expected_refresh,
                    )
                raise

            # 续期期间若用户已退出或重新登录，expected_refresh_token 不匹配则放弃写回
            with ACCOUNTS_STORAGE_LOCK:
                saved = save_bangumi_oauth_account(
                    self._settings,
                    access_token=bundle.access_token,
                    refresh_token=bundle.refresh_token,
                    expires_at=bundle.expires_at,
                    reauth_required=False,
                    expected_refresh_token=expected_refresh,
                )
            if not saved:
                raise AccountError(
                    AccountErrorKind.NOT_LOGGED_IN,
                    "Bangumi session changed during refresh.",
                )
            return bundle.access_token

    def metadata_bangumi_token(self) -> str:
        """供资料抓取使用（会联网，勿在主线程调用）；登录失效时降级为手填 Token 或匿名访问。"""
        state = self.bangumi_state()
        if state.reauth_required:
            return state.manual_token
        try:
            return self.ensure_bangumi_token()
        except AccountError as exc:
            logger.info("Bangumi 登录不可用，资料抓取降级: %s", exc.kind.value)
            return state.manual_token

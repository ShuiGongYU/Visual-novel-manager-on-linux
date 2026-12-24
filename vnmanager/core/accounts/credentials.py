from __future__ import annotations

from dataclasses import dataclass
import os
import threading
import time
from typing import Any, Optional

from core import config
from core.settings_manager import SettingsManager

ENV_BANGUMI_CLIENT_ID = "VNMANAGER_BANGUMI_CLIENT_ID"
ENV_BANGUMI_CLIENT_SECRET = "VNMANAGER_BANGUMI_CLIENT_SECRET"

# 提前 5 分钟触发刷新，避免请求发出时恰好过期
BANGUMI_REFRESH_SKEW_SECONDS = 300

# 保护账号配置节的读-改-写，避免登录/续期/退出互相覆盖
ACCOUNTS_STORAGE_LOCK = threading.RLock()


@dataclass(frozen=True)
class BangumiAppCredentials:
    """Bangumi OAuth 应用凭据。"""

    client_id: str = ""
    client_secret: str = ""

    @property
    def is_available(self) -> bool:
        return bool(self.client_id.strip() and self.client_secret.strip())

    def __repr__(self) -> str:
        return f"BangumiAppCredentials(available={self.is_available})"


@dataclass(frozen=True)
class VndbAccountState:
    token: str = ""
    user_id: str = ""
    username: str = ""
    avatar_path: str = ""

    @property
    def logged_in(self) -> bool:
        return bool(self.token.strip())

    def __repr__(self) -> str:
        return f"VndbAccountState(logged_in={self.logged_in}, user_id={self.user_id!r}, username={self.username!r})"


@dataclass(frozen=True)
class BangumiAccountState:
    access_token: str = ""
    refresh_token: str = ""
    expires_at: int = 0
    user_id: str = ""
    # username 为 Bangumi 唯一用户名，用于接口路径；nickname 仅作界面展示
    username: str = ""
    nickname: str = ""
    avatar_path: str = ""
    reauth_required: bool = False
    manual_token: str = ""

    @property
    def display_name(self) -> str:
        return self.nickname or self.username

    @property
    def oauth_logged_in(self) -> bool:
        return bool(self.access_token.strip())

    @property
    def logged_in(self) -> bool:
        return bool(self.access_token.strip() or self.manual_token.strip())

    @property
    def uses_manual_token(self) -> bool:
        return not self.access_token.strip() and bool(self.manual_token.strip())

    def needs_refresh(self, now: Optional[float] = None, skew_seconds: int = BANGUMI_REFRESH_SKEW_SECONDS) -> bool:
        if not self.refresh_token.strip() or self.expires_at <= 0:
            return False
        current = time.time() if now is None else float(now)
        return current >= (self.expires_at - max(0, int(skew_seconds)))

    def __repr__(self) -> str:
        return (
            f"BangumiAccountState(oauth_logged_in={self.oauth_logged_in}, "
            f"uses_manual_token={self.uses_manual_token}, "
            f"reauth_required={self.reauth_required}, "
            f"user_id={self.user_id!r}, username={self.username!r})"
        )


def _load_generated_app_credentials() -> tuple[str, str]:
    try:
        from core.accounts import bangumi_app_creds  # type: ignore[import-not-found]
    except Exception:
        return "", ""
    client_id = str(getattr(bangumi_app_creds, "BANGUMI_CLIENT_ID", "") or "").strip()
    client_secret = str(getattr(bangumi_app_creds, "BANGUMI_CLIENT_SECRET", "") or "").strip()
    return client_id, client_secret


def load_bangumi_app_credentials() -> BangumiAppCredentials:
    """按构建生成模块 → 环境变量顺序读取 Bangumi 应用凭据。"""
    client_id, client_secret = _load_generated_app_credentials()
    if client_id and client_secret:
        return BangumiAppCredentials(client_id=client_id, client_secret=client_secret)
    env_id = str(os.environ.get(ENV_BANGUMI_CLIENT_ID, "") or "").strip()
    env_secret = str(os.environ.get(ENV_BANGUMI_CLIENT_SECRET, "") or "").strip()
    return BangumiAppCredentials(client_id=env_id, client_secret=env_secret)


def is_bangumi_oauth_available() -> bool:
    return load_bangumi_app_credentials().is_available


def _read_accounts_dict(settings: SettingsManager) -> dict[str, Any]:
    raw = settings.get(config.USER_CONF_ACCOUNTS, {})
    return dict(raw) if isinstance(raw, dict) else {}


def _write_accounts_updates(settings: SettingsManager, updates: dict[str, Any]) -> None:
    with ACCOUNTS_STORAGE_LOCK:
        current = _read_accounts_dict(settings)
        current.update(updates)
        settings.set(config.USER_CONF_ACCOUNTS, current)


def read_manual_bangumi_token(settings: SettingsManager) -> str:
    raw = settings.get(config.USER_CONF_METADATA, {})
    if not isinstance(raw, dict):
        return ""
    return str(raw.get(config.USER_CONF_METADATA_BANGUMI_TOKEN, "") or "").strip()


def load_vndb_account(settings: SettingsManager) -> VndbAccountState:
    with ACCOUNTS_STORAGE_LOCK:
        data = _read_accounts_dict(settings)
    return VndbAccountState(
        token=str(data.get(config.USER_CONF_ACCOUNTS_VNDB_TOKEN, "") or "").strip(),
        user_id=str(data.get(config.USER_CONF_ACCOUNTS_VNDB_USER_ID, "") or "").strip(),
        username=str(data.get(config.USER_CONF_ACCOUNTS_VNDB_USERNAME, "") or "").strip(),
        avatar_path=str(data.get(config.USER_CONF_ACCOUNTS_VNDB_AVATAR_PATH, "") or "").strip(),
    )


def save_vndb_account(
    settings: SettingsManager,
    *,
    token: str,
    user_id: str,
    username: str,
    avatar_path: str = "",
) -> None:
    _write_accounts_updates(
        settings,
        {
            config.USER_CONF_ACCOUNTS_VNDB_TOKEN: str(token or "").strip(),
            config.USER_CONF_ACCOUNTS_VNDB_USER_ID: str(user_id or "").strip(),
            config.USER_CONF_ACCOUNTS_VNDB_USERNAME: str(username or "").strip(),
            config.USER_CONF_ACCOUNTS_VNDB_AVATAR_PATH: str(avatar_path or "").strip(),
        },
    )


def clear_vndb_account(settings: SettingsManager) -> str:
    """清除 VNDB 凭据并返回旧头像路径供调用方删除文件。"""
    with ACCOUNTS_STORAGE_LOCK:
        old_avatar = load_vndb_account(settings).avatar_path
        _write_accounts_updates(
            settings,
            {
                config.USER_CONF_ACCOUNTS_VNDB_TOKEN: "",
                config.USER_CONF_ACCOUNTS_VNDB_USER_ID: "",
                config.USER_CONF_ACCOUNTS_VNDB_USERNAME: "",
                config.USER_CONF_ACCOUNTS_VNDB_AVATAR_PATH: "",
            },
        )
        return old_avatar


def load_bangumi_account(settings: SettingsManager) -> BangumiAccountState:
    with ACCOUNTS_STORAGE_LOCK:
        data = _read_accounts_dict(settings)
        manual_token = read_manual_bangumi_token(settings)
    raw_expires = data.get(config.USER_CONF_ACCOUNTS_BANGUMI_EXPIRES_AT, 0)
    try:
        expires_at = max(0, int(raw_expires or 0))
    except (TypeError, ValueError):
        expires_at = 0
    return BangumiAccountState(
        access_token=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN, "") or "").strip(),
        refresh_token=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN, "") or "").strip(),
        expires_at=expires_at,
        user_id=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID, "") or "").strip(),
        username=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_USERNAME, "") or "").strip(),
        nickname=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_NICKNAME, "") or "").strip(),
        avatar_path=str(data.get(config.USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH, "") or "").strip(),
        reauth_required=data.get(config.USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED, False) is True,
        manual_token=manual_token,
    )


def save_bangumi_oauth_account(
    settings: SettingsManager,
    *,
    access_token: str,
    refresh_token: str,
    expires_at: int,
    user_id: Optional[str] = None,
    username: Optional[str] = None,
    nickname: Optional[str] = None,
    avatar_path: Optional[str] = None,
    reauth_required: bool = False,
    expected_refresh_token: Optional[str] = None,
) -> bool:
    """原子保存 Bangumi OAuth 凭据；若指定 expected_refresh_token 且已变化则放弃写入。"""
    updates: dict[str, Any] = {
        config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN: str(access_token or "").strip(),
        config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN: str(refresh_token or "").strip(),
        config.USER_CONF_ACCOUNTS_BANGUMI_EXPIRES_AT: max(0, int(expires_at or 0)),
        config.USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED: bool(reauth_required),
    }
    if user_id is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID] = str(user_id).strip()
    if username is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_USERNAME] = str(username).strip()
    if nickname is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_NICKNAME] = str(nickname).strip()
    if avatar_path is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH] = str(avatar_path).strip()

    with ACCOUNTS_STORAGE_LOCK:
        current = _read_accounts_dict(settings)
        if expected_refresh_token is not None:
            stored_refresh = str(
                current.get(config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN, "") or ""
            ).strip()
            if stored_refresh != str(expected_refresh_token).strip():
                return False
        current.update(updates)
        settings.set(config.USER_CONF_ACCOUNTS, current)
        return True


def save_bangumi_profile(
    settings: SettingsManager,
    *,
    expected_access_token: str,
    user_id: Optional[str] = None,
    username: Optional[str] = None,
    nickname: Optional[str] = None,
    avatar_path: Optional[str] = None,
) -> bool:
    """只更新 Bangumi 资料字段，避免覆盖后台续期的新凭证。"""
    updates: dict[str, Any] = {}
    if user_id is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID] = str(user_id).strip()
    if username is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_USERNAME] = str(username).strip()
    if nickname is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_NICKNAME] = str(nickname).strip()
    if avatar_path is not None:
        updates[config.USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH] = str(avatar_path).strip()

    with ACCOUNTS_STORAGE_LOCK:
        current = _read_accounts_dict(settings)
        stored_access = str(
            current.get(config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN, "") or ""
        ).strip()
        if not stored_access:
            return False
        stored_user_id = str(
            current.get(config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID, "") or ""
        ).strip()
        target_user_id = str(user_id or "").strip()
        if stored_user_id:
            if target_user_id != stored_user_id:
                return False
        elif stored_access != str(expected_access_token or "").strip():
            return False
        if updates:
            current.update(updates)
            settings.set(config.USER_CONF_ACCOUNTS, current)
        return True


def mark_bangumi_reauth_required(
    settings: SettingsManager,
    required: bool = True,
    *,
    expected_refresh_token: Optional[str] = None,
) -> bool:
    with ACCOUNTS_STORAGE_LOCK:
        current = _read_accounts_dict(settings)
        if expected_refresh_token is not None:
            stored_refresh = str(
                current.get(config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN, "") or ""
            ).strip()
            if stored_refresh != str(expected_refresh_token).strip():
                return False
        current[config.USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED] = bool(required)
        settings.set(config.USER_CONF_ACCOUNTS, current)
        return True


def clear_bangumi_oauth_account(settings: SettingsManager) -> str:
    """清除 Bangumi OAuth 凭据（保留用户手填的 metadata.bangumi_token），返回旧头像路径。"""
    with ACCOUNTS_STORAGE_LOCK:
        old_avatar = load_bangumi_account(settings).avatar_path
        _write_accounts_updates(
            settings,
            {
                config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_EXPIRES_AT: 0,
                config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_USERNAME: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_NICKNAME: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH: "",
                config.USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED: False,
            },
        )
        return old_avatar

from __future__ import annotations

import logging
import secrets
import time
from typing import Callable, Optional

from PySide6.QtCore import Signal

from core import config
from core.accounts.bangumi_client import BangumiAccountClient, BangumiUserInfo, build_bangumi_authorize_url
from core.accounts.collection_sync import SyncPreview
from core.accounts.credentials import load_bangumi_app_credentials
from core.accounts.errors import AccountError, AccountErrorKind
from services.accounts.accounts_service import AccountsService
from services.accounts.collection_sync_service import CollectionSyncService, SyncConfirmResult
from services.accounts.comment_publish_service import (
    ACTION_CLEAR,
    ACTION_STATE_SYNC,
    CommentPublishRequest,
    CommentPublishResult,
    CommentPublishService,
)
from services.accounts.record_pull_service import RecordPullService
from services.accounts.oauth_listener import BangumiOAuthCallbackServer
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_PROFILE_RETRY_DELAYS = (10.0, 30.0)


def _describe_failure(exc: Exception) -> str:
    """只取错误类型与 HTTP 状态，异常正文可能带敏感信息。"""
    if not isinstance(exc, AccountError):
        return type(exc).__name__
    # raise ... from None 仍会在 __context__ 保留原始异常
    source = type(exc.__context__ or exc).__name__
    status = exc.status_code if exc.status_code is not None else "-"
    return f"{exc.kind.value}, {source}, HTTP {status}"


class VndbLoginWorker(ManagedThread):
    """后台校验 VNDB Token 及其权限；结果交回主线程写盘。"""

    login_succeeded = Signal(dict)
    login_failed = Signal(str, str)

    def __init__(self, service: AccountsService, token: str) -> None:
        super().__init__()
        self._service = service
        self._token = str(token or "").strip()

    def run(self) -> None:
        try:
            info = self._service.verify_vndb_token(self._token)
        except AccountError as exc:
            self.login_failed.emit(exc.kind.value, exc.message)
            return
        except Exception as exc:
            self.login_failed.emit(AccountErrorKind.UNKNOWN.value, type(exc).__name__)
            return
        self.login_succeeded.emit(
            {
                "token": self._token,
                "user_id": info.user_id,
                "username": info.username,
                "permissions": list(info.permissions),
            }
        )


class BangumiOAuthWorker(ManagedThread):
    """后台执行 Bangumi OAuth 回调监听与换 Token；结果交回主线程写盘。"""

    authorize_url_ready = Signal(str)
    login_succeeded = Signal(dict)
    login_failed = Signal(str, str)

    def __init__(
        self,
        service: AccountsService,
        *,
        port: int = config.BANGUMI_OAUTH_CALLBACK_PORT,
        timeout_seconds: float = 180.0,
        client_factory: Callable[[str], BangumiAccountClient] = BangumiAccountClient,
    ) -> None:
        super().__init__()
        self._service = service
        self._port = int(port)
        self._timeout_seconds = float(timeout_seconds)
        self._client_factory = client_factory
        self._server: Optional[BangumiOAuthCallbackServer] = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self._server is not None:
            self._server.cancel()

    def run(self) -> None:
        creds = load_bangumi_app_credentials()
        if not creds.is_available:
            self.login_failed.emit(
                AccountErrorKind.UNAVAILABLE.value,
                "Bangumi web sign-in is not configured in this build.",
            )
            return

        state = secrets.token_urlsafe(24)
        server = BangumiOAuthCallbackServer(expected_state=state, port=self._port)
        self._server = server
        step = "启动回调监听"
        try:
            actual_port = server.start()
            redirect_uri = (
                f"http://{config.BANGUMI_OAUTH_CALLBACK_HOST}:{actual_port}{config.BANGUMI_OAUTH_CALLBACK_PATH}"
            )
            auth_url = build_bangumi_authorize_url(creds.client_id, redirect_uri, state)
            self.authorize_url_ready.emit(auth_url)

            step = "等待授权回调"
            callback = server.wait_for_callback(
                timeout_seconds=self._timeout_seconds,
                is_cancelled=lambda: self._cancelled or self.isInterruptionRequested(),
            )
            if self._cancelled or self.isInterruptionRequested():
                return

            step = "换取凭证"
            client = self._client_factory("")
            bundle = client.exchange_code(
                client_id=creds.client_id,
                client_secret=creds.client_secret,
                code=callback.code,
                redirect_uri=redirect_uri,
            )
        except AccountError as exc:
            if exc.kind == AccountErrorKind.OAUTH_CANCELLED:
                return
            logger.warning("Bangumi 登录在“%s”失败: %s", step, _describe_failure(exc))
            self.login_failed.emit(exc.kind.value, exc.message)
            return
        except Exception as exc:
            logger.warning("Bangumi 登录在“%s”失败: %s", step, _describe_failure(exc))
            self.login_failed.emit(AccountErrorKind.UNKNOWN.value, type(exc).__name__)
            return
        finally:
            server.close()
            self._server = None

        self.login_succeeded.emit(
            {
                "access_token": bundle.access_token,
                "refresh_token": bundle.refresh_token,
                "expires_at": bundle.expires_at,
                "user_id": bundle.user_id,
            }
        )


class BangumiProfileWorker(ManagedThread):
    """后台补全 Bangumi 昵称与头像，仅对网络与限流错误做有限次重试。"""

    profile_updated = Signal()

    def __init__(self, service: AccountsService) -> None:
        super().__init__()
        self._service = service

    def _wait_before_retry(self, delay: float) -> bool:
        deadline = time.monotonic() + delay
        while not self.isInterruptionRequested():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            time.sleep(min(0.1, remaining))
        return False

    def run(self) -> None:
        user_info: Optional[BangumiUserInfo] = None
        max_attempts = len(_PROFILE_RETRY_DELAYS) + 1
        for attempt in range(max_attempts):
            if self.isInterruptionRequested():
                return
            step = "读取用户资料" if user_info is None else "下载头像"
            try:
                if user_info is None:
                    saved, user_info = self._service.fetch_and_save_bangumi_profile()
                    if not saved:
                        return
                    self.profile_updated.emit()
                if self.isInterruptionRequested():
                    return
                if not str(user_info.avatar_url or "").strip():
                    return
                step = "下载头像"
                if self._service.fetch_and_save_bangumi_avatar(user_info):
                    self.profile_updated.emit()
                return
            except AccountError as exc:
                logger.warning("Bangumi 补全资料在“%s”失败: %s", step, _describe_failure(exc))
                if exc.kind not in (AccountErrorKind.NETWORK, AccountErrorKind.RATE_LIMITED):
                    return
            except Exception as exc:
                logger.warning("Bangumi 补全资料在“%s”失败: %s", step, _describe_failure(exc))
                return
            if attempt >= len(_PROFILE_RETRY_DELAYS):
                return
            if not self._wait_before_retry(_PROFILE_RETRY_DELAYS[attempt]):
                return


class CollectionSyncPreviewWorker(ManagedThread):
    """后台读取远端收藏并生成差异预览。"""

    preview_ready = Signal(int, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        service: CollectionSyncService,
        request_id: int,
        game_name: str,
        platform: str,
        direction: str,
    ) -> None:
        super().__init__()
        self._service = service
        self._request_id = int(request_id)
        self._game_name = game_name
        self._platform = platform
        self._direction = direction

    def run(self) -> None:
        try:
            preview = self._service.preview(self._game_name, self._platform, self._direction)
        except AccountError as exc:
            self.failed.emit(self._request_id, exc.kind.value, exc.message)
            return
        except Exception as exc:
            self.failed.emit(self._request_id, AccountErrorKind.UNKNOWN.value, type(exc).__name__)
            return
        self.preview_ready.emit(self._request_id, preview)


class CollectionSyncConfirmWorker(ManagedThread):
    """后台校验快照并执行上传或写回本地。"""

    completed = Signal(int, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        service: CollectionSyncService,
        request_id: int,
        preview: SyncPreview,
    ) -> None:
        super().__init__()
        self._service = service
        self._request_id = int(request_id)
        self._preview = preview

    def run(self) -> None:
        try:
            result: SyncConfirmResult = self._service.confirm(self._preview)
        except AccountError as exc:
            self.failed.emit(self._request_id, exc.kind.value, exc.message)
            return
        except Exception as exc:
            self.failed.emit(self._request_id, AccountErrorKind.UNKNOWN.value, type(exc).__name__)
            return
        self.completed.emit(self._request_id, result)


class CommentPublishWorker(ManagedThread):
    """后台执行单条 Bangumi 短评上传或清空，不读写 GameManager。"""

    completed = Signal(int, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        service: CommentPublishService,
        request: CommentPublishRequest,
    ) -> None:
        super().__init__()
        self._service = service
        self._request = request

    def run(self) -> None:
        if self._request.action == ACTION_CLEAR:
            action_label = "清空"
        elif self._request.action == ACTION_STATE_SYNC:
            action_label = "状态/评分同步"
        else:
            action_label = "上传"
        try:
            result: CommentPublishResult = self._service.execute(self._request)
        except AccountError as exc:
            logger.warning("Bangumi 短评%s失败: %s", action_label, _describe_failure(exc))
            self.failed.emit(self._request.request_id, exc.kind.value, self._request.action)
            return
        except Exception as exc:
            logger.warning("Bangumi 短评%s失败: %s", action_label, _describe_failure(exc))
            self.failed.emit(self._request.request_id, AccountErrorKind.UNKNOWN.value, self._request.action)
            return
        self.completed.emit(self._request.request_id, result)


class RecordPullWorker(ManagedThread):
    """后台分页读取一个或多个平台的线上收藏列表，不读写 GameManager。"""

    completed = Signal(int, dict)
    failed = Signal(int, str, str)

    def __init__(
        self,
        service: RecordPullService,
        request_id: int,
        platforms: list[str],
    ) -> None:
        super().__init__()
        self._service = service
        self._request_id = int(request_id)
        self._platforms = list(platforms)

    def run(self) -> None:
        result: dict[str, dict] = {}
        current = ""
        try:
            for plat in self._platforms:
                current = plat
                result[plat] = self._service.fetch_platform_records(plat)
        except AccountError as exc:
            logger.warning("%s 拉取线上记录失败: %s", current or "账号", _describe_failure(exc))
            self.failed.emit(self._request_id, current, exc.kind.value)
            return
        except Exception as exc:
            logger.warning("%s 拉取线上记录失败: %s", current or "账号", _describe_failure(exc))
            self.failed.emit(self._request_id, current, AccountErrorKind.UNKNOWN.value)
            return
        self.completed.emit(self._request_id, result)

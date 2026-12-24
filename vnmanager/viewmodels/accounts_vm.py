from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.accounts.bangumi_client import BangumiTokenBundle
from core.accounts.errors import AccountErrorKind
from core.accounts.vndb_client import VndbAuthInfo
from services.accounts.accounts_service import AccountsService
from services.accounts.workers import BangumiOAuthWorker, BangumiProfileWorker, VndbLoginWorker
from services.desktop_service import DesktopService


class AccountsModel(QObject):
    """VNDB 与 Bangumi 账号登录状态与流程视图模型，注册为 QML 单例 Accounts。"""

    changed = Signal()
    vndbChanged = Signal()
    bangumiChanged = Signal()
    loggedIn = Signal(str)
    loggedOut = Signal(str)
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        service: Optional[AccountsService] = None,
        vndb_worker_factory: Callable[[AccountsService, str], Any] = VndbLoginWorker,
        bangumi_worker_factory: Callable[[AccountsService], Any] = BangumiOAuthWorker,
        profile_worker_factory: Callable[[AccountsService], Any] = BangumiProfileWorker,
        url_opener: Callable[[str], Any] = DesktopService.open_url,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._service = service if service is not None else AccountsService()
        self._vndb_worker_factory = vndb_worker_factory
        self._bangumi_worker_factory = bangumi_worker_factory
        self._profile_worker_factory = profile_worker_factory
        self._url_opener = url_opener

        self._vndb_worker: Optional[Any] = None
        self._bangumi_worker: Optional[Any] = None
        self._profile_worker: Optional[Any] = None
        self._retired: list[Any] = []

        self._vndb_error = ""
        self._bangumi_error = ""
        self._vndb_busy = False
        self._bangumi_busy = False

        self._vndb_logged_in = False
        self._vndb_username = ""
        self._vndb_avatar_path = ""

        self._bangumi_logged_in = False
        self._bangumi_oauth_logged_in = False
        self._bangumi_uses_manual_token = False
        self._bangumi_reauth_required = False
        self._bangumi_username = ""
        self._bangumi_nickname = ""
        self._bangumi_avatar_path = ""

        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("AccountsModel", text)

    def _error_message(self, kind: str, detail: str) -> str:
        mapping = {
            AccountErrorKind.NOT_LOGGED_IN.value: self._tr("You are not signed in."),
            AccountErrorKind.INVALID_TOKEN.value: self._tr("The token is invalid or expired. Please sign in again."),
            AccountErrorKind.INSUFFICIENT_PERMISSION.value: self._tr(
                "The token is missing required listread or listwrite permissions."
            ),
            AccountErrorKind.RATE_LIMITED.value: self._tr("Too many requests. Please try again later."),
            AccountErrorKind.NETWORK.value: self._tr("Network error while contacting the service."),
            AccountErrorKind.OAUTH_DENIED.value: self._tr("Authorization was denied."),
            AccountErrorKind.OAUTH_TIMEOUT.value: self._tr("Sign-in timed out. Please try again."),
            AccountErrorKind.PORT_IN_USE.value: self._tr("The local callback port is already in use."),
            AccountErrorKind.STATE_MISMATCH.value: self._tr("Security verification failed. Please try again."),
            AccountErrorKind.UNAVAILABLE.value: self._tr("Web sign-in is not available in this build."),
        }
        return mapping.get(kind, detail or self._tr("Sign-in failed. Please try again."))

    def _emit_vndb(self) -> None:
        self.vndbChanged.emit()
        self.changed.emit()

    def _emit_bangumi(self) -> None:
        self.bangumiChanged.emit()
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        vndb = self._service.vndb_state()
        self._vndb_logged_in = vndb.logged_in
        self._vndb_username = vndb.username
        self._vndb_avatar_path = vndb.avatar_path

        bgm = self._service.bangumi_state()
        self._bangumi_logged_in = bgm.logged_in
        self._bangumi_oauth_logged_in = bgm.oauth_logged_in
        self._bangumi_uses_manual_token = bgm.uses_manual_token
        self._bangumi_reauth_required = bgm.reauth_required
        self._bangumi_username = bgm.username
        self._bangumi_nickname = bgm.nickname
        self._bangumi_avatar_path = bgm.avatar_path
        self.vndbChanged.emit()
        self.bangumiChanged.emit()
        self.changed.emit()

    vndbLoggedIn = Property(bool, lambda self: self._vndb_logged_in, notify=vndbChanged)
    vndbUsername = Property(str, lambda self: self._vndb_username, notify=vndbChanged)
    vndbAvatarPath = Property(str, lambda self: self._vndb_avatar_path, notify=vndbChanged)
    vndbBusy = Property(bool, lambda self: self._vndb_busy, notify=vndbChanged)
    vndbErrorText = Property(str, lambda self: self._vndb_error, notify=vndbChanged)
    vndbTokensUrl = Property(str, lambda self: config.VNDB_TOKENS_URL, constant=True)

    bangumiLoggedIn = Property(bool, lambda self: self._bangumi_logged_in, notify=bangumiChanged)
    bangumiOAuthLoggedIn = Property(bool, lambda self: self._bangumi_oauth_logged_in, notify=bangumiChanged)
    bangumiUsesManualToken = Property(bool, lambda self: self._bangumi_uses_manual_token, notify=bangumiChanged)
    bangumiReauthRequired = Property(bool, lambda self: self._bangumi_reauth_required, notify=bangumiChanged)
    bangumiUsername = Property(str, lambda self: self._bangumi_username, notify=bangumiChanged)
    bangumiNickname = Property(str, lambda self: self._bangumi_nickname, notify=bangumiChanged)
    bangumiDisplayName = Property(
        str,
        lambda self: self._bangumi_nickname or self._bangumi_username,
        notify=bangumiChanged,
    )
    bangumiAvatarPath = Property(str, lambda self: self._bangumi_avatar_path, notify=bangumiChanged)
    bangumiBusy = Property(bool, lambda self: self._bangumi_busy, notify=bangumiChanged)
    bangumiErrorText = Property(str, lambda self: self._bangumi_error, notify=bangumiChanged)
    bangumiWebLoginAvailable = Property(
        bool,
        lambda self: self._service.bangumi_oauth_available(),
        notify=bangumiChanged,
    )

    def _forget(self, worker: Any) -> None:
        if worker in self._retired:
            self._retired.remove(worker)

    def _release_vndb_worker(self) -> None:
        worker, self._vndb_worker = self._vndb_worker, None
        if worker is None:
            return
        for sig, slot in (
            (worker.login_succeeded, self._on_vndb_success),
            (worker.login_failed, self._on_vndb_failed),
        ):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        if hasattr(worker, "requestInterruption"):
            worker.requestInterruption()
        if worker.isRunning():
            self._retired.append(worker)
            worker.finished.connect(lambda w=worker: self._forget(w))

    def _release_bangumi_worker(self) -> None:
        worker, self._bangumi_worker = self._bangumi_worker, None
        if worker is None:
            return
        for sig, slot in (
            (worker.authorize_url_ready, self._on_bangumi_auth_url),
            (worker.login_succeeded, self._on_bangumi_success),
            (worker.login_failed, self._on_bangumi_failed),
        ):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        if hasattr(worker, "cancel"):
            worker.cancel()
        if hasattr(worker, "requestInterruption"):
            worker.requestInterruption()
        if worker.isRunning():
            self._retired.append(worker)
            worker.finished.connect(lambda w=worker: self._forget(w))

    def _release_profile_worker(self) -> None:
        worker, self._profile_worker = self._profile_worker, None
        if worker is None:
            return
        worker.requestInterruption()
        if worker.isRunning():
            self._retired.append(worker)
            worker.finished.connect(lambda w=worker: self._forget(w))

    def _start_profile_worker(self) -> None:
        self._release_profile_worker()
        worker = self._profile_worker_factory(self._service)
        worker.profile_updated.connect(self.refresh)
        # 续期失败会改变“需要重新登录”状态
        worker.finished.connect(self.refresh)
        self._profile_worker = worker
        worker.start()

    def ensure_bangumi_profile(self) -> None:
        """资料缺失时在后台补全昵称与头像，不阻塞启动。"""
        if self._profile_worker is not None or not self._service.needs_bangumi_profile():
            return
        self._start_profile_worker()

    @Slot(str)
    def login(self, platform: str) -> None:
        target = str(platform or "").strip().lower()
        if target == "vndb":
            self._url_opener(config.VNDB_TOKENS_URL)
            return
        if target != "bangumi":
            return
        if self._bangumi_worker is not None:
            return
        if not self._service.bangumi_oauth_available():
            msg = self._tr("Web sign-in is not available in this build.")
            self._bangumi_error = msg
            self._emit_bangumi()
            self.errorOccurred.emit("bangumi", msg)
            return

        self._bangumi_error = ""
        self._bangumi_busy = True
        worker = self._bangumi_worker_factory(self._service)
        worker.authorize_url_ready.connect(self._on_bangumi_auth_url)
        worker.login_succeeded.connect(self._on_bangumi_success)
        worker.login_failed.connect(self._on_bangumi_failed)
        self._bangumi_worker = worker
        self._emit_bangumi()
        worker.start()

    @Slot(str)
    def submitVndbToken(self, token: str) -> None:
        clean_token = str(token or "").strip()
        if not clean_token:
            msg = self._tr("Please enter a VNDB token.")
            self._vndb_error = msg
            self._emit_vndb()
            self.errorOccurred.emit("vndb", msg)
            return
        if self._vndb_worker is not None:
            return
        self._vndb_error = ""
        self._vndb_busy = True
        worker = self._vndb_worker_factory(self._service, clean_token)
        worker.login_succeeded.connect(self._on_vndb_success)
        worker.login_failed.connect(self._on_vndb_failed)
        self._vndb_worker = worker
        self._emit_vndb()
        worker.start()

    @Slot(str)
    def cancel(self, platform: str) -> None:
        target = str(platform or "").strip().lower()
        if target == "vndb":
            self._release_vndb_worker()
            self._vndb_busy = False
            self._emit_vndb()
        elif target == "bangumi":
            self._release_bangumi_worker()
            self._bangumi_busy = False
            self._emit_bangumi()

    @Slot(str)
    def logout(self, platform: str) -> None:
        target = str(platform or "").strip().lower()
        if target == "vndb":
            self._release_vndb_worker()
            self._vndb_busy = False
            self._vndb_error = ""
            self._service.logout_vndb()
            self.refresh()
            self.loggedOut.emit("vndb")
        elif target == "bangumi":
            self._release_bangumi_worker()
            self._release_profile_worker()
            self._bangumi_busy = False
            self._bangumi_error = ""
            self._service.logout_bangumi()
            self.refresh()
            self.loggedOut.emit("bangumi")

    def _on_vndb_success(self, info: dict) -> None:
        self._release_vndb_worker()
        if info.get("token"):
            self._service.save_vndb_login(
                str(info.get("token", "")),
                VndbAuthInfo(
                    user_id=str(info.get("user_id", "")),
                    username=str(info.get("username", "")),
                    permissions=tuple(info.get("permissions") or ()),
                ),
            )
        self._vndb_busy = False
        self._vndb_error = ""
        self.refresh()
        self.loggedIn.emit("vndb")

    def _on_vndb_failed(self, kind: str, detail: str) -> None:
        self._release_vndb_worker()
        self._vndb_busy = False
        msg = self._error_message(kind, detail)
        self._vndb_error = msg
        self._emit_vndb()
        self.errorOccurred.emit("vndb", msg)

    def _on_bangumi_auth_url(self, url: str) -> None:
        if url.startswith(("https://", "http://")):
            self._url_opener(url)

    def _on_bangumi_success(self, info: dict) -> None:
        self._release_bangumi_worker()
        logged_in = bool(info.get("access_token"))
        if logged_in:
            bundle = BangumiTokenBundle(
                access_token=str(info.get("access_token", "")),
                refresh_token=str(info.get("refresh_token", "")),
                expires_at=int(info.get("expires_at") or 0),
                user_id=str(info.get("user_id", "")),
            )
            self._service.complete_bangumi_oauth(bundle)
        self._bangumi_busy = False
        self._bangumi_error = ""
        self.refresh()
        self.loggedIn.emit("bangumi")
        if logged_in:
            self._start_profile_worker()

    def _on_bangumi_failed(self, kind: str, detail: str) -> None:
        self._release_bangumi_worker()
        self._bangumi_busy = False
        msg = self._error_message(kind, detail)
        self._bangumi_error = msg
        self._emit_bangumi()
        self.errorOccurred.emit("bangumi", msg)

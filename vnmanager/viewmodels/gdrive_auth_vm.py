import logging
from typing import Any, Callable, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication

from core import config
from core.gdrive_manager import GdriveManager
from core.settings_manager import SettingsManager
from services.desktop_service import DesktopService
from services.workers.gdrive_workers import GdriveDeviceFlowWorker

logger = logging.getLogger(__name__)


class GdriveAuthModel(QObject):
    """Google Drive 设备码登录流程：状态、设备码与错误文案，供设置窗口内的登录面板展示。"""

    visibleChanged = Signal()
    stateChanged = Signal()
    userCodeChanged = Signal()
    verificationUrlChanged = Signal()
    errorTextChanged = Signal()
    loggedIn = Signal()
    errorOccurred = Signal(str, str)

    def __init__(
        self,
        *,
        settings: Optional[SettingsManager] = None,
        worker_factory: Callable[[str, str], Any] = GdriveDeviceFlowWorker,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._settings_override = settings
        self._worker_factory = worker_factory
        self._worker: Optional[Any] = None
        self._retired: list[Any] = []

        self._visible = False
        self._state = "idle"
        self._user_code = ""
        self._verification_url = ""
        self._error_text = ""

    @property
    def _settings(self) -> SettingsManager:
        # SettingsManager 是进程内单例，按需获取以便测试替换
        return self._settings_override if self._settings_override is not None else SettingsManager()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GdriveAuthModel", text)

    def get_visible(self) -> bool:
        return self._visible

    visible = Property(bool, get_visible, notify=visibleChanged)

    def get_state(self) -> str:
        return self._state

    state = Property(str, get_state, notify=stateChanged)

    def get_user_code(self) -> str:
        return self._user_code

    userCode = Property(str, get_user_code, notify=userCodeChanged)

    def get_verification_url(self) -> str:
        return self._verification_url

    verificationUrl = Property(str, get_verification_url, notify=verificationUrlChanged)

    def get_error_text(self) -> str:
        return self._error_text

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    def _set_visible(self, visible: bool) -> None:
        if visible != self._visible:
            self._visible = visible
            self.visibleChanged.emit()

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.stateChanged.emit()

    def _set_error(self, text: str) -> None:
        if text != self._error_text:
            self._error_text = text
            self.errorTextChanged.emit()

    def _clear_flow_data(self) -> None:
        self._user_code = ""
        self._verification_url = ""
        self.userCodeChanged.emit()
        self.verificationUrlChanged.emit()
        self._set_error("")

    def _credentials(self) -> tuple[str, str]:
        savedata = self._settings.get(config.USER_CONF_SAVEDATA, {})
        savedata = savedata if isinstance(savedata, dict) else {}
        return (
            str(savedata.get(config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID, "") or "").strip(),
            str(savedata.get(config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET, "") or "").strip(),
        )

    @Slot()
    def start(self) -> None:
        if self._worker is not None:
            return
        client_id, client_secret = self._credentials()
        if not client_id or not client_secret:
            self.errorOccurred.emit(
                self._tr("Missing Credentials"),
                self._tr("Please enter both the Google Client ID and Client Secret before signing in."),
            )
            return

        self._clear_flow_data()
        worker = self._worker_factory(client_id, client_secret)
        worker.device_code_ready.connect(self._on_device_code_ready)
        worker.login_success.connect(self._on_login_success)
        worker.login_failed.connect(self._on_login_failed)
        worker.login_timeout.connect(self._on_login_timeout)
        self._worker = worker
        self._set_state("requesting")
        self._set_visible(True)
        worker.start()

    @Slot()
    def cancel(self) -> None:
        self._release_worker()
        self._set_state("idle")
        self._clear_flow_data()
        self._set_visible(False)

    @Slot()
    def copyCode(self) -> None:
        if self._user_code:
            QGuiApplication.clipboard().setText(self._user_code)

    @Slot()
    def openVerification(self) -> None:
        url = self._verification_url
        if url.startswith(("https://", "http://")):
            DesktopService.open_url(url)

    def _release_worker(self) -> None:
        """断开信号并通知线程退出；仍在运行的线程保留引用直到结束。"""
        worker, self._worker = self._worker, None
        if worker is None:
            return
        for signal, slot in (
            (worker.device_code_ready, self._on_device_code_ready),
            (worker.login_success, self._on_login_success),
            (worker.login_failed, self._on_login_failed),
            (worker.login_timeout, self._on_login_timeout),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        worker.cancel()
        if worker.isRunning():
            self._retired.append(worker)
            worker.finished.connect(lambda w=worker: self._forget(w))

    def _forget(self, worker: Any) -> None:
        if worker in self._retired:
            self._retired.remove(worker)

    def _on_device_code_ready(self, device_info: dict) -> None:
        self._user_code = str(device_info.get("user_code", ""))
        self._verification_url = str(device_info.get("verification_url", ""))
        self.userCodeChanged.emit()
        self.verificationUrlChanged.emit()
        self._set_state("waiting")

    def _on_login_success(self, token_data: dict) -> None:
        GdriveManager.save_credentials(token_data)
        self._release_worker()
        self._set_state("idle")
        self._clear_flow_data()
        self._set_visible(False)
        self.loggedIn.emit()

    def _on_login_failed(self, message: str) -> None:
        self._fail(str(message))

    def _on_login_timeout(self) -> None:
        self._fail(self._tr("Sign-in timed out. Please try again."))

    def _fail(self, text: str) -> None:
        self._release_worker()
        self._set_error(text)
        self._set_state("error")

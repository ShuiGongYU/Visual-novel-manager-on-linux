from PySide6.QtCore import Signal

from core.gdrive_manager import GdriveManager
from services.managed_thread import ManagedThread


class GdriveDeviceFlowWorker(ManagedThread):
    """
    Background poller for the device flow. Runs request_device_code() first
    (emitted via device_code_ready), then polls until success/timeout/error.
    """
    device_code_ready = Signal(dict)   # user_code, verification_url, etc.
    login_success = Signal(dict)       # full token response
    login_failed = Signal(str)         # error message
    login_timeout = Signal()

    def __init__(self, client_id: str, client_secret: str, timeout_seconds: int = 60):
        super().__init__()
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_seconds = timeout_seconds
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            device_info = GdriveManager.request_device_code(self.client_id)
        except Exception as e:
            self.login_failed.emit(f"Failed to start sign-in: {e}")
            return

        self.device_code_ready.emit(device_info)

        device_code = device_info["device_code"]
        interval = device_info.get("interval", 5)
        elapsed = 0

        while elapsed < self.timeout_seconds:
            if self._cancelled or self.isInterruptionRequested():
                return

            # 分段休眠以便退出时及时响应中断
            slept_ms = 0
            target_ms = interval * 1000
            while slept_ms < target_ms:
                if self._cancelled or self.isInterruptionRequested():
                    return
                step_ms = min(200, target_ms - slept_ms)
                self.msleep(step_ms)
                slept_ms += step_ms
            elapsed += interval

            try:
                token_data = GdriveManager.poll_once(self.client_id, self.client_secret, device_code)
            except Exception as e:
                self.login_failed.emit(str(e))
                return

            if token_data:
                self.login_success.emit(token_data)
                return

        self.login_timeout.emit()

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from core import config
from core.gdrive_manager import GdriveManager
from core.settings_manager import SettingsManager
from viewmodels.gdrive_auth_vm import GdriveAuthModel


class _FakeWorker(QObject):
    device_code_ready = Signal(dict)
    login_success = Signal(dict)
    login_failed = Signal(str)
    login_timeout = Signal()
    finished = Signal()

    def __init__(self, client_id, client_secret):
        super().__init__()
        self.client_id = client_id
        self.client_secret = client_secret
        self.started = False
        self.cancelled = False
        self.running = True

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def isRunning(self):
        return self.running


def _set_credentials(client_id="cid", client_secret="secret"):
    SettingsManager().set(
        config.USER_CONF_SAVEDATA,
        {
            config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID: client_id,
            config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET: client_secret,
        },
    )


def _make():
    workers = []

    def factory(client_id, client_secret):
        worker = _FakeWorker(client_id, client_secret)
        workers.append(worker)
        return worker

    return GdriveAuthModel(worker_factory=factory), workers


def test_start_without_credentials_reports_missing_credentials(qapp):
    model, workers = _make()
    errors = []
    model.errorOccurred.connect(lambda title, text: errors.append((title, text)))

    model.start()
    assert [title for title, _ in errors] == ["Missing Credentials"]
    assert workers == []
    assert model.state == "idle"
    assert model.visible is False

    _set_credentials("cid", "   ")
    model.start()
    assert len(errors) == 2


def test_device_code_ready_then_success_saves_token_and_closes(qapp, monkeypatch):
    _set_credentials(" cid ", "secret")
    saved = []
    monkeypatch.setattr(GdriveManager, "save_credentials", staticmethod(lambda token: saved.append(token)))
    model, workers = _make()
    logged_in = []
    model.loggedIn.connect(lambda: logged_in.append(True))

    model.start()
    assert model.state == "requesting"
    assert model.visible is True
    assert workers[0].started is True
    assert (workers[0].client_id, workers[0].client_secret) == ("cid", "secret")

    workers[0].device_code_ready.emit(
        {"user_code": "ABCD-1234", "verification_url": "https://www.google.com/device"}
    )
    assert model.state == "waiting"
    assert model.userCode == "ABCD-1234"
    assert model.verificationUrl == "https://www.google.com/device"

    workers[0].login_success.emit({"refresh_token": "r"})
    assert saved == [{"refresh_token": "r"}]
    assert logged_in == [True]
    assert model.state == "idle"
    assert model.visible is False
    assert model.userCode == ""


def test_failure_and_timeout_keep_panel_open_with_error_text(qapp):
    _set_credentials()
    model, workers = _make()

    model.start()
    workers[0].login_failed.emit("access_denied")
    assert model.state == "error"
    assert model.errorText == "access_denied"
    assert model.visible is True
    assert workers[0].cancelled is True

    # 失败后可直接再次发起
    model.start()
    assert len(workers) == 2
    assert model.state == "requesting"
    assert model.errorText == ""

    workers[1].login_timeout.emit()
    assert model.state == "error"
    assert model.errorText == "Sign-in timed out. Please try again."


def test_cancel_stops_worker_and_ignores_late_signals(qapp, monkeypatch):
    _set_credentials()
    saved = []
    monkeypatch.setattr(GdriveManager, "save_credentials", staticmethod(lambda token: saved.append(token)))
    model, workers = _make()
    logged_in = []
    model.loggedIn.connect(lambda: logged_in.append(True))

    model.start()
    worker = workers[0]
    model.cancel()
    assert worker.cancelled is True
    assert model.state == "idle"
    assert model.visible is False

    # 线程仍在跑时保留引用，取消后到达的结果不再处理
    worker.device_code_ready.emit({"user_code": "X", "verification_url": "https://x"})
    worker.login_success.emit({"refresh_token": "late"})
    worker.login_failed.emit("late failure")
    assert model.userCode == ""
    assert model.state == "idle"
    assert saved == []
    assert logged_in == []
    assert len(model._retired) == 1

    worker.running = False
    worker.finished.emit()
    assert model._retired == []


def test_start_is_ignored_while_flow_running(qapp):
    _set_credentials()
    model, workers = _make()
    model.start()
    model.start()
    assert len(workers) == 1


def test_copy_code_and_open_verification_guard(qapp, monkeypatch):
    from services.desktop_service import DesktopService

    _set_credentials()
    opened = []
    monkeypatch.setattr(DesktopService, "open_url", staticmethod(lambda url: opened.append(url)))
    model, workers = _make()

    model.copyCode()
    model.openVerification()
    assert opened == []

    model.start()
    workers[0].device_code_ready.emit({"user_code": "COPY-ME", "verification_url": "https://www.google.com/device"})
    model.copyCode()
    assert QGuiApplication.clipboard().text() == "COPY-ME"
    model.openVerification()
    assert opened == ["https://www.google.com/device"]

    workers[0].device_code_ready.emit({"user_code": "X", "verification_url": "javascript:alert(1)"})
    model.openVerification()
    assert opened == ["https://www.google.com/device"]

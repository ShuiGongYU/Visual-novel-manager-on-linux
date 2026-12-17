from PySide6.QtCore import QObject, Signal

from core import config
from core.platform_profile import Feature, PlatformProfile
from core.system_utils import SystemUtils
from viewmodels.about_vm import AboutModel
from viewmodels.system_info_vm import SystemInfoModel


class _FakeWorker(QObject):
    results_ready = Signal(dict, dict)
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.started = False

    def start(self):
        self.started = True


class _FakeUpdateWorker(QObject):
    results_ready = Signal(str, str)
    finished = Signal()

    def start(self):
        pass


def _row(model, key):
    return next(row for row in model.rows if row["key"] == key)


def test_system_info_rows_start_pending_and_filter_by_platform(qapp):
    full = SystemInfoModel(worker_factory=_FakeWorker)
    keys = [row["key"] for row in full.rows]
    assert keys[:6] == ["app_version", "os", "kernel", "desktop", "cpu", "gpu"]
    assert "vulkan_support" in keys and "gamescope" in keys and "upscale" in keys
    assert f"gstreamer:{SystemUtils.GSTREAMER_PACKAGES[0]}" in keys
    assert _row(full, "app_version")["value"].startswith(config.VERSION)
    assert _row(full, "os")["value"] == "…"

    limited = SystemInfoModel(
        platform=PlatformProfile("test", frozenset({Feature.GAMESCOPE})), worker_factory=_FakeWorker
    )
    limited_keys = [row["key"] for row in limited.rows]
    assert "gamescope" in limited_keys
    assert "vulkan_support" not in limited_keys
    assert "upscale" not in limited_keys
    assert not any(key.startswith("gstreamer:") for key in limited_keys)


def test_system_info_results_fill_rows_and_refresh_is_single_flight(qapp):
    workers = []

    def factory():
        worker = _FakeWorker()
        workers.append(worker)
        return worker

    model = SystemInfoModel(worker_factory=factory)
    loading = []
    model.loadingChanged.connect(lambda: loading.append(model.loading))

    model.refresh()
    model.refresh()
    assert len(workers) == 1
    assert workers[0].started is True
    assert model.loading is True

    packages = {pkg: False for pkg in SystemUtils.GSTREAMER_PACKAGES}
    packages["gstreamer"] = True
    workers[0].results_ready.emit(
        {
            "os": "Arch Linux",
            "kernel": "6.1",
            "desktop_environment": "KDE",
            "session_type": "wayland",
            "cpu": "CPU X",
            "gpu": "GPU Y",
        },
        {
            "vulkan_support": True,
            "gamescope": True,
            "gamescope_version": "3.15",
            "upscale": False,
            "umu_run": True,
            "winetricks": False,
            "gstreamer_packages": packages,
        },
    )
    workers[0].finished.emit()

    assert _row(model, "os")["value"] == "Arch Linux"
    assert _row(model, "desktop")["value"] == "KDE - wayland"
    assert _row(model, "vulkan_support") == {
        "key": "vulkan_support", "label": "Vulkan Support", "value": "Supported", "state": "ok",
    }
    assert _row(model, "gamescope")["value"] == "Installed  (v3.15)"
    assert _row(model, "upscale")["state"] == "missing"
    assert _row(model, "umu_run")["value"] == "Installed"
    assert _row(model, "winetricks")["state"] == "missing"
    assert _row(model, "gstreamer:gstreamer")["state"] == "ok"
    assert _row(model, "gstreamer:gst-libav")["state"] == "missing"
    assert model.loading is False
    assert loading == [True, False]

    # 结束后可再次采集
    model.refresh()
    assert len(workers) == 2


def test_system_info_empty_result_shows_question_marks_but_keeps_version(qapp):
    worker = _FakeWorker()
    model = SystemInfoModel(worker_factory=lambda: worker)
    model.refresh()
    worker.results_ready.emit({}, {})
    assert _row(model, "os")["value"] == "?"
    assert _row(model, "gamescope")["value"] == "?"
    assert _row(model, "app_version")["value"].startswith(config.VERSION)


def test_about_reports_newer_version_only_when_tag_differs(qapp):
    worker = _FakeUpdateWorker()
    model = AboutModel(worker_factory=lambda: worker)
    assert model.version == config.VERSION
    assert model.githubUrl == config.GIT_URL
    assert model.showWineprefixGuide is True
    changes = []
    model.newerChanged.connect(lambda: changes.append(model.newerTag))

    model.check()
    model.check()
    worker.results_ready.emit("v" + config.VERSION.lstrip("v"), "https://example.com/same")
    assert model.newerTag == ""
    assert changes == []

    worker.results_ready.emit("v99.0.0", "https://example.com/new")
    assert model.newerTag == "v99.0.0"
    assert model.newerUrl == "https://example.com/new"
    assert changes == ["v99.0.0"]

    worker.finished.emit()
    assert model._worker is None


def test_about_open_url_rejects_non_http_and_hides_guide_without_wine(qapp, monkeypatch):
    from services.desktop_service import DesktopService

    opened = []
    monkeypatch.setattr(DesktopService, "open_url", staticmethod(lambda url: opened.append(url)))
    model = AboutModel(
        platform=PlatformProfile("test", frozenset()), worker_factory=_FakeUpdateWorker
    )
    assert model.showWineprefixGuide is False
    model.openUrl("https://github.com")
    model.openUrl("ftp://example.com")
    assert opened == ["https://github.com"]

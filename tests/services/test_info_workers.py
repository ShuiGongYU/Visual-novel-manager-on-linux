from core.system_utils import SystemUtils
from services.workers.system_info_workers import SystemInfoWorker
from services.workers.update_workers import UpdateCheckWorker


def _run_and_collect(worker, signal):
    results = []
    signal.connect(lambda *args: results.append(args))
    worker.run()
    return results


def test_system_info_worker_emits_results_and_empty_on_failure(qapp, monkeypatch):
    monkeypatch.setattr(SystemUtils, "get_system_info", staticmethod(lambda: {"os": "X"}))
    monkeypatch.setattr(SystemUtils, "get_software_support", staticmethod(lambda: {"umu_run": True}))
    worker = SystemInfoWorker()
    assert _run_and_collect(worker, worker.results_ready) == [({"os": "X"}, {"umu_run": True})]

    def _boom():
        raise RuntimeError("no probes")

    monkeypatch.setattr(SystemUtils, "get_system_info", staticmethod(_boom))
    worker = SystemInfoWorker()
    assert _run_and_collect(worker, worker.results_ready) == [({}, {})]


def test_update_worker_emits_only_with_tag_and_url(qapp, monkeypatch):
    monkeypatch.setattr(SystemUtils, "get_latest_release_info", staticmethod(lambda: ("v1.2.3", "https://x/y")))
    worker = UpdateCheckWorker()
    assert _run_and_collect(worker, worker.results_ready) == [("v1.2.3", "https://x/y")]

    monkeypatch.setattr(SystemUtils, "get_latest_release_info", staticmethod(lambda: (None, None)))
    worker = UpdateCheckWorker()
    assert _run_and_collect(worker, worker.results_ready) == []

import threading

import pytest
from PySide6.QtTest import QTest

from core.runner_manager import RunnerFetchError
from services.runner_install_service import RunnerInstallService
from services.task_queue import TaskQueue
from services.workers.runner_workers import RunnerReleasesWorker, format_runner_fetch_error


def test_runner_install_service_enqueue_and_progress_throttle(qapp, tmp_path):
    base_dir = tmp_path / "runners"
    base_dir.mkdir()
    tar_path = tmp_path / "wine-10-amd64.tar.xz"
    tar_path.write_bytes(b"fake-tar")

    extracted = []
    seen_events = []

    class _FakeManager:
        def get_runner_download(self, rel, arch, progress_callback=None, cancel_event=None):
            assert arch == "amd64"
            assert rel["tag"] == "10.0"
            seen_events.append(cancel_event)
            for p in (0, 3, 5, 5, 7, 10, 50, 100):
                progress_callback(p)
            return tar_path

        def extract_tar(self, path, dest, tag, compression="gz", cancel_event=None):
            seen_events.append(cancel_event)
            extracted.append((path, dest, tag, compression))
            return True

    q = TaskQueue()
    logs = []
    q.output.connect(logs.append)

    RunnerInstallService.enqueue_install(
        q,
        _FakeManager(),
        base_dir,
        "wine",
        {"tag": "10.0", "has_amd64": True},
        arch="amd64",
    )
    assert [item["desc"] for item in q._queue] == [
        "Downloading Version 10.0",
        "Extracting runner",
    ]

    # 同步顺序调用两个可调用任务验证 5% 节流输出、cancel_event 透传与解压参数
    ev = threading.Event()
    q._queue[0]["cmd"](logger=logs.append, cancel_event=ev)
    q._queue[1]["cmd"](logger=logs.append, cancel_event=ev)

    progress_lines = [line for line in logs if line.startswith("[Progress]")]
    assert progress_lines == [
        "[Progress] 0% complete...",
        "[Progress] 5% complete...",
        "[Progress] 10% complete...",
        "[Progress] 50% complete...",
        "[Progress] 100% complete...",
    ]
    assert extracted == [(tar_path, base_dir, "10.0", "xz")]
    assert seen_events == [ev, ev]


def test_runner_install_service_errors(tmp_path):
    tar_path = tmp_path / "ge.tar.gz"
    tar_path.write_bytes(b"fake")

    class _EmptyDownloadMgr:
        def get_runner_download(self, rel, progress_callback=None, cancel_event=None):
            return None

    q1 = TaskQueue()
    RunnerInstallService.enqueue_install(q1, _EmptyDownloadMgr(), tmp_path, "proton", {"tag": "GE-9-1"})
    with pytest.raises(RuntimeError, match="Installation failed"):
        q1._queue[0]["cmd"](logger=lambda _msg: None)

    class _FailExtractMgr:
        def get_runner_download(self, rel, progress_callback=None, cancel_event=None):
            return tar_path

        def extract_tar(self, path, dest, tag, compression="gz", cancel_event=None):
            assert compression == "gz"
            return False

    q2 = TaskQueue()
    RunnerInstallService.enqueue_install(q2, _FailExtractMgr(), tmp_path, "proton", {"tag": "GE-9-1"})
    q2._queue[0]["cmd"](logger=lambda _msg: None)
    with pytest.raises(Exception, match="Extraction failed"):
        q2._queue[1]["cmd"](logger=lambda _msg: None)


def test_format_runner_fetch_error_variants():
    assert "429" in format_runner_fetch_error(RunnerFetchError("rate_limit", "rl", status_code=429))
    assert "502" in format_runner_fetch_error(RunnerFetchError("http_error", "http", status_code=502))
    assert "invalid" in format_runner_fetch_error(RunnerFetchError("invalid_json", "bad")).lower()
    assert "network" in format_runner_fetch_error(RunnerFetchError("network_error", "net")).lower()


def test_runner_releases_worker_success_error_and_cancel(qapp):
    class _OkMgr:
        def get_runner_all_releases(self, page=1):
            return [{"tag": f"v{page}"}]

    received = []
    w_ok = RunnerReleasesWorker(_OkMgr(), page=2)
    w_ok.releasesReady.connect(lambda p, rels, err: received.append((p, rels, err)))
    w_ok.start()
    assert w_ok.wait(2000)
    qapp.processEvents()
    assert received == [(2, [{"tag": "v2"}], "")]

    class _ErrMgr:
        def get_runner_all_releases(self, page=1):
            raise ConnectionError("offline")

    errors = []
    w_err = RunnerReleasesWorker(_ErrMgr(), page=1)
    w_err.releasesReady.connect(lambda p, rels, err: errors.append((p, rels, err)))
    w_err.start()
    assert w_err.wait(2000)
    qapp.processEvents()
    assert errors == [(1, [], "offline")]

    class _SlowMgr:
        def get_runner_all_releases(self, page=1):
            QTest.qWait(20)
            return [{"tag": "stale"}]

    cancelled = []
    w_cancel = RunnerReleasesWorker(_SlowMgr(), page=3)
    w_cancel.releasesReady.connect(lambda p, rels, err: cancelled.append((p, rels, err)))
    w_cancel.cancel()
    w_cancel.run()
    qapp.processEvents()
    assert cancelled == []

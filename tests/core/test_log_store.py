from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys

from core.log_store import (
    SegmentedLogWriter,
    list_sessions,
    prune_sessions,
    prune_total,
)


def _touch_session(directory: Path, stem: str, content: bytes = b"x", prev: bytes | None = None, crash: bytes | None = None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{stem}.log").write_bytes(content)
    if prev is not None:
        (directory / f"{stem}.1.log").write_bytes(prev)
    if crash is not None:
        (directory / f"{stem}.crash").write_bytes(crash)


def test_writer_creates_unique_files_for_same_timestamp_and_pid(tmp_path):
    writer1 = SegmentedLogWriter(tmp_path)
    writer2 = SegmentedLogWriter(tmp_path)
    try:
        assert writer1.path != writer2.path
        assert writer1.path.exists()
        assert writer2.path.exists()
        writer1.write_line("first")
        writer2.write_line("second")
        assert writer1.path.read_text(encoding="utf-8") == "first\n"
        assert writer2.path.read_text(encoding="utf-8") == "second\n"
    finally:
        writer1.close()
        writer2.close()


def test_writer_keeps_at_most_two_segments(tmp_path):
    writer = SegmentedLogWriter(tmp_path, max_bytes=40)
    try:
        for i in range(10):
            writer.write_line(f"line-{i:02d}-" + "a" * 20)
        sessions = list_sessions(tmp_path)
        assert len(sessions) == 1
        assert len(sessions[0].segments) == 2
        prev_seg, curr_seg = sessions[0].segments
        assert prev_seg.name == f"{writer.stem}.1.log"
        assert curr_seg.name == f"{writer.stem}.log"
        assert "line-09-" in curr_seg.read_text(encoding="utf-8")
        # 超过两段的旧内容已被覆盖
        combined = prev_seg.read_text(encoding="utf-8") + curr_seg.read_text(encoding="utf-8")
        assert "line-00-" not in combined
    finally:
        writer.close()


def test_writer_swallows_oserror_without_raising(tmp_path, monkeypatch):
    writer = SegmentedLogWriter(tmp_path)
    try:
        def _fail_write(_fd, _data):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "write", _fail_write)
        writer.write_line("should not raise")
    finally:
        writer.close()


def test_writer_recovers_after_log_file_deleted_externally(tmp_path):
    writer = SegmentedLogWriter(tmp_path / "logs", max_bytes=40)
    try:
        writer.write_line("before-" + "a" * 20)
        shutil.rmtree(tmp_path / "logs")
        writer.write_line("lost-" + "b" * 20)
        writer.write_line("after-" + "c" * 20)
        assert "after-" in writer.path.read_text(encoding="utf-8")
    finally:
        writer.close()


def test_failed_rotation_keeps_both_segments_and_retries(tmp_path, monkeypatch):
    writer = SegmentedLogWriter(tmp_path, max_bytes=40)
    real_open = os.open

    def _fail_open(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    def _read_segments():
        return [p.read_text(encoding="utf-8") for p in list_sessions(tmp_path)[0].segments]

    try:
        writer.write_line("one-" + "a" * 30)
        writer.write_line("two-" + "b" * 30)
        monkeypatch.setattr(os, "open", _fail_open)
        writer.write_line("three-" + "c" * 30)
        monkeypatch.setattr(os, "open", real_open)
        prev_text, curr_text = _read_segments()
        assert "one-" in prev_text
        assert "two-" in curr_text and "three-" in curr_text

        writer.write_line("four-" + "d" * 30)
        prev_text, curr_text = _read_segments()
        assert "three-" in prev_text
        assert "four-" in curr_text
    finally:
        writer.close()


def test_writer_removes_empty_file_on_close(tmp_path):
    writer = SegmentedLogWriter(tmp_path)
    writer.close()
    assert list_sessions(tmp_path) == []


def test_empty_crash_file_is_not_reported_as_crash(tmp_path):
    _touch_session(tmp_path, "20260101-000001-1", crash=b"")
    _touch_session(tmp_path, "20260102-000001-1", crash=b"Fatal Python error")
    assert [s.crashed for s in list_sessions(tmp_path)] == [True, False]


def test_writer_works_without_flock_support(tmp_path, monkeypatch):
    def _unsupported(*_args):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(fcntl, "flock", _unsupported)
    writer = SegmentedLogWriter(tmp_path)
    try:
        writer.write_line("still written")
        assert writer.path.read_text(encoding="utf-8") == "still written\n"
    finally:
        writer.close()


def test_list_sessions_sorts_newest_first_and_ignores_invalid(tmp_path):
    _touch_session(tmp_path, "20260101-000001-100", b"old")
    _touch_session(tmp_path, "20260102-000001-100", b"new", prev=b"prev", crash=b"")
    (tmp_path / "random.log").write_text("ignore", encoding="utf-8")
    (tmp_path / "20260102-000001-100.1.crash").write_text("ignore", encoding="utf-8")
    (tmp_path / "subdir").mkdir()

    sessions = list_sessions(tmp_path)
    assert [s.stem for s in sessions] == ["20260102-000001-100", "20260101-000001-100"]
    newest = sessions[0]
    assert [p.name for p in newest.segments] == [
        "20260102-000001-100.1.log",
        "20260102-000001-100.log",
    ]
    assert newest.crash_path is not None
    assert newest.size == len(b"new") + len(b"prev")


def test_prune_sessions_skips_locked_sessions(tmp_path):
    _touch_session(tmp_path, "20200101-000001-1", b"unlocked-old")
    _touch_session(tmp_path, "20200101-000002-2", b"unlocked-mid")
    locked = SegmentedLogWriter(tmp_path)
    # 改时间戳确保 locked 在旧队列里，验证靠 flock 而非时间保留
    locked_old_path = tmp_path / "20200101-000000-99.log"
    os.replace(locked.path, locked_old_path)
    locked._path = locked_old_path
    locked._stem = "20200101-000000-99"
    try:
        _touch_session(tmp_path, "20260101-000001-3", b"newest")
        prune_sessions(tmp_path, keep=1)
        remaining = {s.stem for s in list_sessions(tmp_path)}
        assert "20260101-000001-3" in remaining
        assert "20200101-000000-99" in remaining
        assert "20200101-000001-1" not in remaining
        assert "20200101-000002-2" not in remaining
    finally:
        locked.close()


def test_prune_total_removes_oldest_and_empty_dirs(tmp_path):
    game_a = tmp_path / "game-a"
    game_b = tmp_path / "game-b"
    _touch_session(game_a, "20260101-000001-1", b"a" * 50)
    _touch_session(game_b, "20260102-000001-2", b"b" * 50)
    _touch_session(game_b, "20260103-000001-3", b"c" * 50)

    prune_total(tmp_path, max_bytes=100)
    assert not game_a.exists()
    assert [s.stem for s in list_sessions(game_b)] == ["20260103-000001-3", "20260102-000001-2"]


def test_two_subprocesses_write_concurrently_without_corruption(tmp_path):
    app_dir = Path(__file__).resolve().parent.parent.parent / "vnmanager"
    worker = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from core.log_store import SegmentedLogWriter;"
        "w = SegmentedLogWriter(sys.argv[2]);"
        "tag = sys.argv[3];"
        "[w.write_line(f'{tag}-{i:04d}-payload') for i in range(200)];"
        "w.close()"
    )
    p1 = subprocess.Popen([sys.executable, "-c", worker, str(app_dir), str(tmp_path), "P1"])
    p2 = subprocess.Popen([sys.executable, "-c", worker, str(app_dir), str(tmp_path), "P2"])
    assert p1.wait(timeout=15) == 0
    assert p2.wait(timeout=15) == 0

    sessions = list_sessions(tmp_path)
    assert len(sessions) == 2
    seen_tags = set()
    for session in sessions:
        assert len(session.segments) == 1
        raw = session.segments[0].read_bytes()
        assert b"\x00" not in raw
        lines = raw.decode("utf-8").splitlines()
        assert len(lines) == 200
        tag = lines[0].split("-")[0]
        seen_tags.add(tag)
        assert lines == [f"{tag}-{i:04d}-payload" for i in range(200)]
    assert seen_tags == {"P1", "P2"}

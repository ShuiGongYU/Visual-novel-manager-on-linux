from __future__ import annotations

import os
from pathlib import Path

from core.game_log import (
    GameLogRecorder,
    LogTail,
    delete_game_logs,
    game_log_dir,
    iter_run_lines,
    list_game_runs,
    migrate_game_logs,
)
from core.game_manager import GameManager
from core.log_redaction import REDACTED, clear_registered_secrets, register_secret


def _fake_session_file(directory: Path, stem: str, content: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stem}.log"
    path.write_text(content, encoding="utf-8")
    return path


def test_recorder_writes_redacted_header_and_footer_and_prunes_to_five():
    register_secret("super-secret-arg-999")
    try:
        target_dir = game_log_dir("CLANNAD")
        for i in range(1, 5):
            _fake_session_file(target_dir, f"2026010{i}-000001-100", f"# game: CLANNAD\nold-{i}\n")

        recorder = GameLogRecorder(
            "CLANNAD",
            prefix="default",
            runner="proton-ge",
            command=["wine", "game.exe", "--url=https://example.com?token=abc123", "super-secret-arg-999"],
        )
        assert recorder.write_line("GET https://example.com/?access_token=body-token-1") is True
        recorder.finish(0)
        assert recorder.write_line("too late") is False

        second = GameLogRecorder("CLANNAD")
        second.write_line("sixth run")
        second.finish(7)

        runs = list_game_runs("CLANNAD")
        assert len(runs) == 5
        newest = runs[0]
        assert newest.exit_code == 7
        assert newest.duration_seconds is not None and newest.duration_seconds >= 0.0
        assert newest.running is False

        text = "\n".join(iter_run_lines(runs[1]))
        for leaked in ("abc123", "super-secret-arg-999", "body-token-1", "too late"):
            assert leaked not in text
        assert REDACTED in text
        assert runs[1].exit_code == 0
    finally:
        clear_registered_secrets()


def test_active_session_is_not_pruned_and_reports_running():
    target_dir = game_log_dir("ActiveGame")
    active = GameLogRecorder("ActiveGame")
    # 把活动文件时间戳改到最旧，验证仅靠 flock 保护不被清理
    old_path = target_dir / "20200101-000000-1.log"
    os.replace(active.path, old_path)
    active._writer._path = old_path
    active._writer._stem = "20200101-000000-1"
    try:
        for i in range(1, 7):
            _fake_session_file(target_dir, f"2026010{i}-000001-200", "line\n")
        extra = GameLogRecorder("ActiveGame")
        extra.finish(0)

        runs = list_game_runs("ActiveGame")
        stems = {r.session.stem for r in runs}
        assert "20200101-000000-1" in stems
        active_run = next(r for r in runs if r.session.stem == "20200101-000000-1")
        assert active_run.running is True
        assert active_run.exit_code is None
    finally:
        active.finish(None)


def test_killed_session_without_footer_has_none_exit_code():
    target_dir = game_log_dir("KilledGame")
    _fake_session_file(target_dir, "20260201-120000-55", "# game: KilledGame\ncrash line\n")

    runs = list_game_runs("KilledGame")
    assert len(runs) == 1
    assert runs[0].running is False
    assert runs[0].exit_code is None
    assert runs[0].duration_seconds is None


def test_recorder_rotation_keeps_readable_lines_without_header():
    recorder = GameLogRecorder("RotateGame", max_bytes=80)
    for i in range(15):
        recorder.write_line(f"entry-{i:02d}-" + "x" * 20)
    recorder.finish(0)

    runs = list_game_runs("RotateGame")
    assert len(runs) == 1
    assert len(runs[0].session.segments) == 2
    assert runs[0].exit_code == 0
    lines = list(iter_run_lines(runs[0]))
    assert any("entry-14-" in line for line in lines)


def test_log_tail_handles_partial_line_multibyte_and_rotation(tmp_path):
    log_path = tmp_path / "live.log"
    tail = LogTail(log_path)
    try:
        # 文件不存在时返回空列表
        assert tail.read_new() == []

        # 写入半行与被截断的多字节 UTF-8 字符
        char_bytes = "中文测试".encode("utf-8")
        log_path.write_bytes(b"first-line\n" + char_bytes[:4])
        assert tail.read_new() == ["first-line"]

        with open(log_path, "ab") as fh:
            fh.write(char_bytes[4:] + b"\n")
        assert tail.read_new() == ["中文测试"]

        # 读到旧段末尾后再切到轮转出的新文件
        with open(log_path, "ab") as fh:
            fh.write(b"before-rotate\n")
        prev_path = tmp_path / "live.1.log"
        os.replace(log_path, prev_path)
        log_path.write_bytes(b"after-rotate-1\nafter-rotate-2\n")

        assert tail.read_new() == ["before-rotate", "after-rotate-1", "after-rotate-2"]
        assert tail.read_new() == []

        # 文件消失时，残留的半行不能和之后新文件的内容拼在一起
        with open(log_path, "ab") as fh:
            fh.write(b"half")
        assert tail.read_new() == []
        log_path.unlink()
        assert tail.read_new() == ["half"]
        log_path.write_bytes(b"recreated\n")
        assert tail.read_new() == ["recreated"]
    finally:
        tail.close()


def test_rename_and_delete_events_sync_game_logs_safely(tmp_path):
    old_dir = game_log_dir("OldTitle")
    _fake_session_file(old_dir, "20260301-100000-1", "old-run\n")
    new_dir = game_log_dir("NewTitle")
    _fake_session_file(new_dir, "20260301-100000-1", "existing-run\n")

    _fake_session_file(old_dir, "20260302-100000-1", "second-run\n")

    GameManager.game_renamed.emit("OldTitle", "NewTitle")
    # 同名文件留在原处，不覆盖已有记录
    assert [path.name for path in old_dir.iterdir()] == ["20260301-100000-1.log"]
    assert (new_dir / "20260301-100000-1.log").read_text(encoding="utf-8") == "existing-run\n"
    assert (new_dir / "20260302-100000-1.log").read_text(encoding="utf-8") == "second-run\n"

    GameManager.game_renamed.emit("NewTitle", "FinalTitle")
    assert not new_dir.exists()
    new_dir = game_log_dir("FinalTitle")
    assert len(list_game_runs("FinalTitle")) == 2

    GameManager.game_deleted.emit("FinalTitle")
    assert not new_dir.exists()

    # 符号链接逃逸到 GAME_LOGS_DIR 之外时，不得删除外部文件
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    keep_file = outside / "keep.txt"
    keep_file.write_text("safe", encoding="utf-8")
    evil_dir = game_log_dir("SymlinkGame")
    evil_dir.parent.mkdir(parents=True, exist_ok=True)
    evil_dir.symlink_to(outside)

    migrate_game_logs("SymlinkGame", "TargetGame")
    delete_game_logs("SymlinkGame")
    assert keep_file.exists()
    assert not game_log_dir("TargetGame").exists()
    evil_dir.unlink()

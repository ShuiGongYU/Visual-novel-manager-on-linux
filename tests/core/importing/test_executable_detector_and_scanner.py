import builtins
import os

from core.importing.executable_detector import ExecutableDetector
from core.importing.models import GameSource
from core.importing.scanners.folder_scanner import LocalFolderScanner, MAX_SCAN_DEPTH


def test_executable_detector_skips_file_header_reads_on_no_perm_fs(tmp_path, monkeypatch):
    game_dir = tmp_path / "NtfsGame"
    game_dir.mkdir()
    sub_dir = game_dir / "data"
    sub_dir.mkdir()

    exe_file = game_dir / "NtfsGame.exe"
    exe_file.write_bytes(b"MZ")
    # 模拟 NTFS 下所有文件均带 0777 权限的非可执行资源文件
    for idx in range(10):
        res = game_dir / f"asset_{idx}.dat"
        res.write_bytes(b"\x7fELFnot_really")
        os.chmod(res, 0o777)
        sub_res = sub_dir / f"sub_asset_{idx}.bin"
        sub_res.write_bytes(b"#!/bin/sh\n")
        os.chmod(sub_res, 0o777)

    monkeypatch.setattr("core.importing.executable_detector.has_real_permissions", lambda _p: False)

    opened_paths = []
    real_open = builtins.open

    def spy_open(file, *args, **kwargs):
        opened_paths.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)

    best, candidates = ExecutableDetector.detect(game_dir)
    assert best == str(exe_file.resolve())
    assert candidates == [str(exe_file.resolve())]
    assert opened_paths == []


def test_executable_detector_probes_top_level_only_on_real_perm_fs(tmp_path, monkeypatch):
    game_dir = tmp_path / "NativeGame"
    game_dir.mkdir()
    sub_dir = game_dir / "bin"
    sub_dir.mkdir()

    top_elf = game_dir / "NativeGame"
    top_elf.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 16)
    os.chmod(top_elf, 0o755)

    # 一级子目录中的无扩展名可执行文件不再做文件头探测
    sub_elf = sub_dir / "helper_bin"
    sub_elf.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 16)
    os.chmod(sub_elf, 0o755)

    monkeypatch.setattr("core.importing.executable_detector.has_real_permissions", lambda _p: True)

    best, candidates = ExecutableDetector.detect(game_dir)
    assert best == str(top_elf.resolve())
    assert str(sub_elf.resolve()) not in candidates


def test_local_folder_scanner_respects_max_depth_and_excluded_dirs(tmp_path):
    root = tmp_path / "Library"
    root.mkdir()

    # 默认排除目录
    for excluded_name in (
        "$RECYCLE.BIN",
        "System Volume Information",
        ".Trash-1000",
        "lost+found",
        ".vnmanager",
        ".lvnm",
    ):
        d = root / excluded_name / "IgnoredGame"
        d.mkdir(parents=True)
        (d / "game.exe").write_bytes(b"MZ")

    # 深度刚好等于 MAX_SCAN_DEPTH 的目录应被发现
    cur_ok = root
    for i in range(MAX_SCAN_DEPTH - 1):
        cur_ok = cur_ok / f"L{i + 1}"
        cur_ok.mkdir()
    game_at_max = cur_ok / "GameAtMax"
    game_at_max.mkdir()
    (game_at_max / "max.exe").write_bytes(b"MZ")

    # 深度超过 MAX_SCAN_DEPTH 的目录不应被发现
    cur_deep = root
    for i in range(MAX_SCAN_DEPTH):
        cur_deep = cur_deep / f"D{i + 1}"
        cur_deep.mkdir()
    game_too_deep = cur_deep / "GameTooDeep"
    game_too_deep.mkdir()
    (game_too_deep / "deep.exe").write_bytes(b"MZ")

    source = GameSource(id="src", name="Src", path=str(root), scan_subfolders=True)
    candidates = LocalFolderScanner.scan(source)
    found_names = {c.clean_name for c in candidates}
    assert "GameAtMax" in found_names
    assert "GameTooDeep" not in found_names
    assert "IgnoredGame" not in found_names


def test_local_folder_scanner_cancel_check_and_callbacks(tmp_path):
    root = tmp_path / "CancelLib"
    root.mkdir()
    for name in ("Game1", "Game2", "Game3"):
        g = root / name
        g.mkdir()
        (g / f"{name}.exe").write_bytes(b"MZ")

    discovered = []
    progress_events = []

    def _on_candidate(cand):
        discovered.append(cand.clean_name)

    def _should_cancel():
        return len(discovered) >= 1

    source = GameSource(id="src", name="Src", path=str(root), scan_subfolders=True)
    candidates, _ = LocalFolderScanner.scan_with_issues(
        source,
        cancel_check=_should_cancel,
        progress_callback=lambda cur, vis, found: progress_events.append((cur, vis, found)),
        candidate_callback=_on_candidate,
    )
    assert len(discovered) == 1
    assert [c.clean_name for c in candidates] == discovered
    assert len(progress_events) >= 1


def test_executable_detector_blacklists_cjk_installer_and_config_tools(tmp_path):
    game_dir = tmp_path / "Fate／hollow ataraxia"
    game_dir.mkdir()

    main_exe = game_dir / "FateFD.exe"
    main_exe.write_bytes(b"MZ" + b"\x00" * 1024)
    checker_exe = game_dir / "「Fate／hollow ataraxia」インストールチェッカ.exe"
    checker_exe.write_bytes(b"MZ" + b"\x00" * 512)
    engine_cfg_exe = game_dir / "エンジン設定.exe"
    engine_cfg_exe.write_bytes(b"MZ" + b"\x00" * 256)
    uninstall_exe = game_dir / "卸载游戏.exe"
    uninstall_exe.write_bytes(b"MZ" + b"\x00" * 256)

    assert ExecutableDetector.is_blacklisted(checker_exe)
    assert ExecutableDetector.is_blacklisted(engine_cfg_exe)
    assert ExecutableDetector.is_blacklisted(uninstall_exe)
    assert not ExecutableDetector.is_blacklisted(main_exe)

    best, candidates = ExecutableDetector.detect(game_dir)
    assert best == str(main_exe.resolve())
    assert candidates[0] == str(main_exe.resolve())
    assert str(checker_exe.resolve()) in candidates


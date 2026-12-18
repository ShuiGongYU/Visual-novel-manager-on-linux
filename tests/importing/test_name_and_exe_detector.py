import os
from pathlib import Path

from core.importing.executable_detector import ExecutableDetector
from core.importing.name_extractor import NameExtractor


def test_name_extractor_cleans_brackets_and_versions():
    raw = "[20240501][某某汉化组] サクラノ詩 【简体中文】 (v1.02) Ver.1.2"
    assert NameExtractor.extract(raw) == "サクラノ詩"

    # 不误伤标题末尾数字
    assert NameExtractor.extract("[汉化] Steins;Gate 0 (1080p)") == "Steins;Gate 0"

    # 保留括号模式
    assert NameExtractor.extract("[Group] Game Title Ver.1.0", remove_brackets=False) == "[Group] Game Title"

    # 自定义正则优先提取首个捕获组
    custom = NameExtractor.extract("Brand - [2025] 《White Album 2》 (CHS)", regex_pattern=r"《(.+?)》")
    assert custom == "White Album 2"

    # 无效正则安全回退
    assert NameExtractor.extract("[Tag] FallbackTitle", regex_pattern="[unclosed") == "FallbackTitle"

    # 清洗后为空时回退原名
    assert NameExtractor.extract("[仅括号内容]") == "[仅括号内容]"
    assert NameExtractor.extract("   ") == ""


def test_executable_detector_prefers_top_level_non_blacklisted_similar_and_non_empty(tmp_path):
    game_dir = tmp_path / "[汉化组] WhiteAlbum2"
    game_dir.mkdir()
    sub_dir = game_dir / "bin"
    sub_dir.mkdir()
    vnmanager_dir = game_dir / ".vnmanager"
    vnmanager_dir.mkdir()
    legacy_lvnm_dir = game_dir / ".lvnm"
    legacy_lvnm_dir.mkdir()
    deep_dir = sub_dir / "nested"
    deep_dir.mkdir()

    # 黑名单与干扰项
    (game_dir / "unins000.exe").write_bytes(b"MZ" * 1000)
    (game_dir / "dxsetup.exe").write_bytes(b"MZ" * 500)
    (game_dir / "config.exe").write_bytes(b"MZ" * 500)
    (vnmanager_dir / "WhiteAlbum2.exe").write_bytes(b"MZ" * 2000)
    (legacy_lvnm_dir / "WhiteAlbum2.exe").write_bytes(b"MZ" * 2000)
    (deep_dir / "too_deep.exe").write_bytes(b"MZ" * 2000)

    # 顶层候选 vs 子目录候选
    top_other = game_dir / "other.exe"
    top_other.write_bytes(b"MZ" * 50)
    top_match = game_dir / "WhiteAlbum2.exe"
    top_match.touch()  # 0 字节也应因目录名高度相似胜出
    sub_match = sub_dir / "WhiteAlbum2.exe"
    sub_match.write_bytes(b"MZ" * 5000)

    best, candidates = ExecutableDetector.detect(game_dir)
    assert best == str(top_match.resolve())
    assert str(vnmanager_dir / "WhiteAlbum2.exe") not in candidates
    assert str(legacy_lvnm_dir / "WhiteAlbum2.exe") not in candidates
    assert str(deep_dir / "too_deep.exe") not in candidates
    assert candidates.index(str(sub_match.resolve())) < candidates.index(str((game_dir / "unins000.exe").resolve()))


def test_executable_detector_handles_sub_exe_over_top_blacklist_and_elf_scripts(tmp_path):
    game_dir = tmp_path / "MyNovel"
    game_dir.mkdir()
    sub_dir = game_dir / "game"
    sub_dir.mkdir()

    # 顶层只有黑名单文件，真实主程序在 1 层子目录中
    (game_dir / "setup.exe").write_bytes(b"MZ" * 1000)
    real_exe = sub_dir / "start.sh"
    real_exe.write_text("#!/bin/sh\nexec ./bin\n", encoding="utf-8")

    # 具有 +x 权限的普通文本文件（非 ELF/shebang）不应被误判为可执行程序
    fake_txt = game_dir / "readme.txt"
    fake_txt.write_text("hello", encoding="utf-8")
    os.chmod(fake_txt, 0o755)

    elf_bin = game_dir / "MyNovel"
    elf_bin.write_bytes(b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 32)
    os.chmod(elf_bin, 0o755)

    best, candidates = ExecutableDetector.detect(game_dir)
    assert str(fake_txt.resolve()) not in candidates
    assert best == str(elf_bin.resolve())
    assert str(real_exe.resolve()) in candidates
    assert candidates.index(str(real_exe.resolve())) < candidates.index(str((game_dir / "setup.exe").resolve()))


def test_executable_detector_size_tiebreaker_for_unrelated_names(tmp_path):
    game_dir = tmp_path / "Folder"
    game_dir.mkdir()

    empty_exe = game_dir / "alpha.exe"
    empty_exe.touch()
    sized_exe = game_dir / "omega.exe"
    sized_exe.write_bytes(b"MZ" * 1024)

    best, _ = ExecutableDetector.detect(game_dir)
    assert best == str(sized_exe.resolve())
    assert ExecutableDetector.detect(tmp_path / "missing") == ("", [])

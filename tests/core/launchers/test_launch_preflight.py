from types import SimpleNamespace

from core.launchers.launch_preflight import (
    LaunchPreflight,
    detect_launch_crash,
    extract_launch_error_summary,
    format_preflight_issues,
)


def test_preflight_detects_missing_executable_and_prefix(tmp_path):
    game = SimpleNamespace(
        path=str(tmp_path / "missing.exe"),
        prefix="missing",
        envvar={},
    )
    issues = LaunchPreflight.check(game, None, available_locales=["en_US.utf8"])
    codes = {i.code for i in issues}
    assert "missing_executable" in codes
    assert "missing_prefix" in codes
    assert all(i.severity == "error" for i in issues)


def test_preflight_detects_missing_runner(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    game = SimpleNamespace(path=str(exe), prefix="wine", envvar={})
    prefix_info = {"type": "wine", "runner": str(tmp_path / "no-such-runner")}

    issues = LaunchPreflight.check(game, prefix_info, available_locales=["en_US.utf8"])
    assert [i.code for i in issues] == ["missing_runner"]
    assert issues[0].severity == "error"


def test_preflight_warns_on_missing_locale_with_non_ascii_path(tmp_path):
    game_dir = tmp_path / "Fate／hollow ataraxia"
    game_dir.mkdir()
    exe = game_dir / "FateFD.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "wine-runner"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    game = SimpleNamespace(
        path=str(exe),
        prefix="wine",
        envvar={"LANG": "ja_JP.UTF-8"},
    )
    prefix_info = {"type": "wine", "runner": str(runner)}

    issues = LaunchPreflight.check(
        game,
        prefix_info,
        available_locales=["C", "C.utf8", "en_US.utf8", "zh_CN.utf8"],
    )
    assert len(issues) == 1
    assert issues[0].code == "missing_locale_non_ascii"
    assert issues[0].severity == "warning"
    assert "non-ASCII" in issues[0].message
    assert "locale-gen" in format_preflight_issues(issues)
    assert issues[0].params == {"key": "LANG", "value": "ja_JP.UTF-8"}


def test_preflight_accepts_installed_locale_case_insensitively(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "wine-runner"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    game = SimpleNamespace(
        path=str(exe),
        prefix="wine",
        envvar={"LANG": "en_US.UTF-8"},
    )
    prefix_info = {"type": "wine", "runner": str(runner)}

    issues = LaunchPreflight.check(game, prefix_info, available_locales=["en_US.utf8"])
    assert issues == []


def test_extract_launch_error_summary_detects_quick_wine_failure_even_zero_exit():
    log = '002c:err:wineboot:process_run_key Error\nwine: failed to open "/tmp/Fate\\xef\\xbc\\x8f/FateFD.exe"\n'
    summary = extract_launch_error_summary(log, returncode=0, elapsed_seconds=0.8)
    assert summary is not None
    assert "failed to open" in summary
    assert "exit code 0" in summary


def test_detect_launch_crash_ignores_generic_no_such_file_on_zero_exit():
    log = "fontconfig warning: /tmp/foo.conf: No such file or directory\n"
    assert detect_launch_crash(log, returncode=0, elapsed_seconds=0.8) is None

    crash = detect_launch_crash(log, returncode=1, elapsed_seconds=0.8)
    assert crash is not None
    assert crash.is_fatal_log is False
    assert "No such file or directory" in crash.log_line


def test_extract_launch_error_summary_detects_quick_nonzero_exit():
    summary = extract_launch_error_summary("some stderr line", returncode=127, elapsed_seconds=1.2)
    assert summary is not None
    assert "exit code 127" in summary
    assert "some stderr line" in summary


def test_extract_launch_error_summary_ignores_normal_or_long_run_exit():
    assert extract_launch_error_summary("ok", returncode=0, elapsed_seconds=1.0) is None
    assert extract_launch_error_summary("wine: failed to open x", returncode=1, elapsed_seconds=12.0) is None


def test_preflight_lang_priority_global_prefix_game_and_steam_lc_all(tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    runner = tmp_path / "wine-runner"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    available = ["C", "C.utf8", "en_US.utf8"]

    # 全局有缺失 LANG，容器未覆盖 -> 报警
    game_empty = SimpleNamespace(path=str(exe), prefix="wine", envvar={})
    issues_global = LaunchPreflight.check(
        game_empty,
        {"type": "wine", "runner": str(runner), "envvar": {}},
        available_locales=available,
        global_env={"LANG": "ja_JP.UTF-8"},
    )
    assert len(issues_global) == 1
    assert issues_global[0].params == {"key": "LANG", "value": "ja_JP.UTF-8"}

    # 容器覆盖全局为已安装 -> 不报警
    issues_prefix_override = LaunchPreflight.check(
        game_empty,
        {"type": "wine", "runner": str(runner), "envvar": {"LANG": "en_US.UTF-8"}},
        available_locales=available,
        global_env={"LANG": "ja_JP.UTF-8"},
    )
    assert issues_prefix_override == []

    # 游戏覆盖容器为缺失 -> 报警
    game_override = SimpleNamespace(path=str(exe), prefix="wine", envvar={"LANG": "zh_CN.UTF-8"})
    issues_game_override = LaunchPreflight.check(
        game_override,
        {"type": "wine", "runner": str(runner), "envvar": {"LANG": "en_US.UTF-8"}},
        available_locales=available,
        global_env={"LANG": "ja_JP.UTF-8"},
    )
    assert len(issues_game_override) == 1
    assert issues_game_override[0].params == {"key": "LANG", "value": "zh_CN.UTF-8"}

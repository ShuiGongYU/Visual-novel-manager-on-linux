from core.execution_manager import ExecutionManager
from core.prefix_manager import PrefixManager
from core.system_utils import SystemUtils
import pytest


def test_create_prefix_explicit_runner_type_proton_even_when_dir_missing(tmp_path, monkeypatch):
    # runner 目录尚不存在（无 proton 标记文件）
    missing_proton_runner = tmp_path / "GE-Proton10-34"

    monkeypatch.setattr(SystemUtils, "get_tool_path", lambda tool: f"/usr/bin/{tool}")
    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env))),
    )

    pm = PrefixManager("bundle-proton")
    assert pm.create_prefix(str(missing_proton_runner), runner_type="proton") is True

    assert len(calls) == 1
    cmd, env = calls[0]
    assert cmd == ["/usr/bin/umu-run", "wineboot", "-u"]
    assert env["PROTONPATH"] == str(missing_proton_runner)
    saved = PrefixManager.get_prefix_info("bundle-proton")
    assert saved is not None
    assert saved["type"] == "proton"


def test_create_prefix_explicit_runner_type_wine_and_invalid_value(tmp_path, monkeypatch):
    runner = tmp_path / "weird-dir"
    runner.mkdir()
    # 即便目录内存在 proton 文件，显式传入 runner_type="wine" 也应按 wine 处理
    (runner / "proton").touch()

    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env))),
    )

    pm = PrefixManager("explicit-wine")
    assert pm.create_prefix(str(runner), runner_type="wine") is True
    assert calls[0][0] == [str(runner / "bin" / "wine"), "wineboot", "-u"]
    assert PrefixManager.get_prefix_info("explicit-wine")["type"] == "wine"

    with pytest.raises(ValueError, match="Unsupported runner_type"):
        PrefixManager("bad-type").create_prefix(str(runner), runner_type="dosbox")

import json
import pytest
from core import config
from core.execution_manager import ExecutionManager
from core.game_manager import GameManager
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils


def _write_prefixes(data: dict):
    config.PREFIXES_DATA.write_text(json.dumps(data, indent=4), encoding="utf-8")


def test_get_prefix_json_and_info_missing_and_present():
    assert PrefixManager.get_prefix_json() == {}
    assert PrefixManager.get_prefix_info("missing") is None

    _write_prefixes({"p1": {"name": "p1", "path": "/tmp/p1", "runner": "/r", "type": "wine"}})
    assert PrefixManager.get_prefix_json()["p1"]["type"] == "wine"
    assert PrefixManager.get_prefix_info("p1")["path"] == "/tmp/p1"


def test_get_all_prefixes_orders_real_reversed_then_emulation_then_native():
    _write_prefixes(
        {
            "first": {"name": "first", "path": "/p/first", "runner": "/r", "type": "wine"},
            "second": {"name": "second", "path": "/p/second", "runner": "/r", "type": "proton"},
        }
    )
    SettingsManager().set(
        config.USER_CONF_EMULATION,
        {config.USER_CONF_EMULATION_PS2_PATH: "/usr/bin/pcsx2"},
    )

    all_prefixes = PrefixManager.get_all_prefixes()
    keys = list(all_prefixes.keys())
    assert keys == ["second", "first", "PS2", config.NATIVE_PREFIX_NAME]
    assert all_prefixes[config.NATIVE_PREFIX_NAME] == {"type": config.NATIVE, "virtual": True}
    assert all_prefixes["PS2"]["type"] == config.EMULATION_PS2


def test_virtual_prefix_helpers_and_is_wine_game():
    _write_prefixes(
        {
            "wine-p": {"name": "wine-p", "path": "/p/w", "runner": "/r", "type": "wine"},
            "proton-p": {"name": "proton-p", "path": "/p/p", "runner": "/r", "type": "proton"},
        }
    )
    assert PrefixManager.is_virtual_prefix_name("Native") is True
    assert PrefixManager.is_virtual_prefix_name("PC-98") is True
    assert PrefixManager.is_virtual_prefix_name("PS2") is True
    assert PrefixManager.is_virtual_prefix_name("wine-p") is False

    assert PrefixManager.get_prefix_type("wine-p") == "wine"
    assert PrefixManager.get_prefix_type("Native") == "native"
    assert PrefixManager.get_prefix_type("unknown") is None

    assert PrefixManager.is_wine_game(GameCard(name="g1", path="/a", prefix="wine-p", vndb="")) is True
    assert PrefixManager.is_wine_game(GameCard(name="g2", path="/a", prefix="proton-p", vndb="")) is True
    assert PrefixManager.is_wine_game(GameCard(name="g3", path="/a", prefix="Native", vndb="")) is False


def test_relocate_metadata_paths_updates_subpaths_only(tmp_path):
    old_base = tmp_path / "old_base"
    new_base = tmp_path / "new_base"
    other_base = tmp_path / "other"

    _write_prefixes(
        {
            "p1": {
                "name": "p1",
                "path": str(old_base / "prefixes" / "p1"),
                "runner": str(old_base / "runners" / "wine-10"),
                "type": "wine",
            },
            "p2": {
                "name": "p2",
                "path": str(other_base / "p2"),
                "runner": str(other_base / "proton"),
                "type": "proton",
            },
        }
    )

    PrefixManager.relocate_metadata_paths(str(old_base), str(new_base))
    updated = PrefixManager.get_prefix_json()
    assert updated["p1"]["path"] == str(new_base.resolve() / "prefixes" / "p1")
    assert updated["p1"]["runner"] == str(new_base.resolve() / "runners" / "wine-10")
    assert updated["p2"]["path"] == str(other_base / "p2")


def test_create_prefix_invokes_wineboot_with_expected_cmd_and_env(tmp_path, monkeypatch):
    runner = tmp_path / "wine-10"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env), kwargs)),
    )

    pm = PrefixManager("my-wine")
    assert pm.create_prefix(str(runner), threetwop=True) is True

    assert len(calls) == 1
    cmd, env, kwargs = calls[0]
    assert cmd == [str(runner / "bin" / "wine"), "wineboot", "-u"]
    assert env["WINEPREFIX"] == str(pm.prefix_path)
    assert env["WINEARCH"] == "win32"
    assert kwargs["wait"] is True

    saved = PrefixManager.get_prefix_info("my-wine")
    assert saved["type"] == "wine"
    assert saved["threetwop"] is True


def test_create_prefix_proton_uses_umu_run_and_rejects_virtual_name(tmp_path, monkeypatch):
    proton_runner = tmp_path / "GE-Proton9-20"
    proton_runner.mkdir()
    (proton_runner / "proton").touch()

    monkeypatch.setattr(SystemUtils, "get_tool_path", lambda tool: f"/usr/bin/{tool}")
    calls = []
    monkeypatch.setattr(
        ExecutionManager,
        "run",
        lambda cmd, env, **kwargs: calls.append((cmd, dict(env))),
    )

    pm = PrefixManager("my-proton")
    assert pm.create_prefix(str(proton_runner)) is True
    cmd, env = calls[0]
    assert cmd == ["/usr/bin/umu-run", "wineboot", "-u"]
    assert env["PROTONPATH"] == str(proton_runner)
    assert env["GAMEID"] == "umu-default"

    with pytest.raises(RuntimeError, match="reserved"):
        PrefixManager("Native").create_prefix(str(proton_runner))


def test_create_prefix_cleans_zombie_dir_on_failure(tmp_path, monkeypatch):
    runner = tmp_path / "wine-10"
    (runner / "bin").mkdir(parents=True)
    (runner / "bin" / "wine").touch()

    def fail_run(*args, **kwargs):
        raise OSError("wineboot crashed")

    monkeypatch.setattr(ExecutionManager, "run", fail_run)

    pm = PrefixManager("zombie")
    with pytest.raises(RuntimeError, match="Creation failed"):
        pm.create_prefix(str(runner))
    assert not pm.prefix_path.exists()


def test_delete_prefix_removes_directory_and_json_entry(tmp_path):
    prefix_dir = config.PREFIXES_DIR / "del-me"
    prefix_dir.mkdir(parents=True)
    (prefix_dir / "drive_c").mkdir()
    _write_prefixes({"del-me": {"name": "del-me", "path": str(prefix_dir), "runner": "/r", "type": "wine"}})

    pm = PrefixManager("del-me")
    assert pm.delete_prefix() is True
    assert not prefix_dir.exists()
    assert PrefixManager.get_prefix_info("del-me") is None


def test_rename_prefix_updates_json_key_and_game_references(tmp_path):
    old_dir = config.PREFIXES_DIR / "old-name"
    old_dir.mkdir(parents=True)
    _write_prefixes({"old-name": {"name": "old-name", "path": str(old_dir), "runner": "/r", "type": "wine"}})
    GameManager.add_game("/games/g.exe", "G1", "old-name", "v1")

    pm = PrefixManager("old-name")
    assert pm.rename_prefix("Native") is False
    assert pm.rename_prefix("new-name") is True
    assert (config.PREFIXES_DIR / "new-name").exists()
    assert PrefixManager.get_prefix_info("old-name") is None
    assert PrefixManager.get_prefix_info("new-name")["name"] == "new-name"
    assert GameManager.get_game("G1").prefix == "new-name"


def test_rename_prefix_updates_path_in_json(tmp_path):
    old_dir = config.PREFIXES_DIR / "old-p"
    old_dir.mkdir(parents=True)
    _write_prefixes({"old-p": {"name": "old-p", "path": str(old_dir), "runner": "/r", "type": "wine"}})

    pm = PrefixManager("old-p")
    pm.rename_prefix("new-p")
    assert PrefixManager.get_prefix_info("new-p")["path"] == str(config.PREFIXES_DIR / "new-p")


@pytest.mark.parametrize(
    ("height", "disable", "expected_dpi"),
    [
        (1080, False, None),
        (1200, False, "144"),
        (1440, False, "168"),
        (1080, True, "96"),
    ],
)
def test_set_prefix_dpi_thresholds(tmp_path, monkeypatch, height, disable, expected_dpi):
    prefix_dir = config.PREFIXES_DIR / "dpi-p"
    prefix_dir.mkdir(parents=True)
    _write_prefixes({"dpi-p": {"name": "dpi-p", "path": str(prefix_dir), "runner": str(tmp_path / "wine"), "type": "wine"}})

    monkeypatch.setattr(SystemUtils, "get_mainscreen_resolution", lambda: (2560, height))
    calls = []
    monkeypatch.setattr(ExecutionManager, "run", lambda cmd, env, **kwargs: calls.append(cmd))

    pm = PrefixManager("dpi-p")
    pm.set_prefix_dpi(disable=disable)

    if expected_dpi is None:
        assert calls == []
    else:
        assert len(calls) == 1
        assert expected_dpi in calls[0]


def test_set_prefix_dpi_when_resolution_is_none(tmp_path, monkeypatch, caplog):
    prefix_dir = config.PREFIXES_DIR / "dpi-none"
    prefix_dir.mkdir(parents=True)
    _write_prefixes({"dpi-none": {"name": "dpi-none", "path": str(prefix_dir), "runner": str(tmp_path / "wine"), "type": "wine"}})

    monkeypatch.setattr(SystemUtils, "get_mainscreen_resolution", lambda: None)
    calls = []
    monkeypatch.setattr(ExecutionManager, "run", lambda cmd, env, **kwargs: calls.append(cmd))

    pm = PrefixManager("dpi-none")
    with caplog.at_level("WARNING"):
        pm.set_prefix_dpi(disable=False)
    assert calls == []
    assert any("resolution" in r.message.lower() for r in caplog.records)

    caplog.clear()
    with caplog.at_level("WARNING"):
        pm.set_prefix_dpi(disable=True)
    assert len(calls) == 1
    assert "96" in calls[0]
    assert any("resolution" in r.message.lower() for r in caplog.records)


def test_corrupted_prefixes_json_preserves_file_and_blocks_writes(caplog):
    raw_corrupt = "{broken json"
    config.PREFIXES_DATA.write_text(raw_corrupt, encoding="utf-8")

    # 只读入口记录日志但不崩溃、不覆盖
    with caplog.at_level("ERROR"):
        assert PrefixManager.get_prefix_json() == {}
        assert PrefixManager.get_prefix_info("any") is None
    assert config.PREFIXES_DATA.read_text(encoding="utf-8") == raw_corrupt
    assert any("prefixes metadata" in r.message.lower() for r in caplog.records)

    # 写入入口必须抛 RuntimeError 且保留原文件
    pm = PrefixManager("p1")
    pm.runner_path = config.WINE_RUNNERS_DIR / "wine-10"
    pm.type = "wine"
    with pytest.raises(RuntimeError, match="corrupted"):
        pm._save_metadata()
    assert config.PREFIXES_DATA.read_text(encoding="utf-8") == raw_corrupt

    with pytest.raises(RuntimeError, match="corrupted"):
        pm.delete_prefix()
    assert config.PREFIXES_DATA.read_text(encoding="utf-8") == raw_corrupt


@pytest.mark.parametrize("rename_return", [False, None])
def test_rename_prefix_aborts_when_folder_rename_fails(tmp_path, monkeypatch, rename_return):
    old_dir = config.PREFIXES_DIR / "keep-me"
    old_dir.mkdir(parents=True)
    _write_prefixes({"keep-me": {"name": "keep-me", "path": str(old_dir), "runner": "/r", "type": "wine"}})
    GameManager.add_game("/games/g.exe", "G1", "keep-me", "v1")

    monkeypatch.setattr(SystemUtils, "rename_folder", lambda src, dst: rename_return)

    pm = PrefixManager("keep-me")
    assert pm.rename_prefix("new-name") is False
    assert pm.name == "keep-me"
    assert pm.prefix_path == old_dir
    assert pm.card.name == "keep-me"
    assert pm.card.path == str(old_dir)
    assert PrefixManager.get_prefix_info("keep-me") is not None
    assert PrefixManager.get_prefix_info("new-name") is None
    assert GameManager.get_game("G1").prefix == "keep-me"


def test_rename_prefix_rolls_back_folder_when_json_write_fails(tmp_path, monkeypatch):
    old_dir = config.PREFIXES_DIR / "rb-old"
    old_dir.mkdir(parents=True)
    _write_prefixes({"rb-old": {"name": "rb-old", "path": str(old_dir), "runner": "/r", "type": "wine"}})
    GameManager.add_game("/games/g.exe", "G1", "rb-old", "v1")

    monkeypatch.setattr(
        PrefixManager,
        "_write_prefixes_file",
        staticmethod(lambda data, target_path=None: (_ for _ in ()).throw(OSError("disk full"))),
    )

    pm = PrefixManager("rb-old")
    assert pm.rename_prefix("rb-new") is False
    assert old_dir.exists()
    assert not (config.PREFIXES_DIR / "rb-new").exists()
    assert pm.name == "rb-old"
    assert pm.prefix_path == old_dir
    assert pm.card.name == "rb-old"
    assert GameManager.get_game("G1").prefix == "rb-old"


def test_install_dxvk_failure_raises_and_leaves_no_partial_cache(tmp_path, monkeypatch):
    import io
    import tarfile
    import requests as req_mod

    prefix_dir = config.PREFIXES_DIR / "dxvk-p"
    (prefix_dir / "drive_c" / "windows" / "system32").mkdir(parents=True)
    _write_prefixes({"dxvk-p": {"name": "dxvk-p", "path": str(prefix_dir), "runner": "/r", "type": "wine"}})

    class _FakeResp:
        def __init__(self, json_data=None, raw=None, status_error=None):
            self._json = json_data
            self.raw = raw
            self._status_error = status_error

        def raise_for_status(self):
            if self._status_error:
                raise self._status_error

        def json(self):
            return self._json

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    # 元数据请求失败应抛出异常
    def _fail_meta(url, **kwargs):
        assert "timeout" in kwargs
        return _FakeResp(status_error=req_mod.HTTPError("500"))

    monkeypatch.setattr(req_mod, "get", _fail_meta)
    pm = PrefixManager("dxvk-p")
    with pytest.raises(RuntimeError, match="DXVK installation failed"):
        pm.install_dxvk()

    # 下载成功但 tarball 损坏不应留下缓存目录且必须抛异常
    def _bad_archive(url, **kwargs):
        assert "timeout" in kwargs
        if "api.github" in url or url == pm.DXVK_API_URL:
            return _FakeResp(
                json_data={
                    "tag_name": "v2.99",
                    "assets": [{"name": "dxvk-2.99.tar.gz", "browser_download_url": "https://dl/dxvk.tar.gz"}],
                }
            )
        return _FakeResp(raw=io.BytesIO(b"corrupted"))

    monkeypatch.setattr(req_mod, "get", _bad_archive)
    with pytest.raises(RuntimeError, match="DXVK installation failed"):
        pm.install_dxvk()
    assert not (config.DXVK_DIR / "v2.99").exists()
    assert list(config.DXVK_DIR.glob(".dxvk-*")) == []

    # 正常安装：原子写入缓存并复制 DLL
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        payload = b"dll-content"
        info = tarfile.TarInfo("dxvk-2.99/x64/d3d11.dll")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    buf.seek(0)

    def _good_archive(url, **kwargs):
        if url == pm.DXVK_API_URL:
            return _FakeResp(
                json_data={
                    "tag_name": "v2.99",
                    "assets": [{"name": "dxvk-2.99.tar.gz", "browser_download_url": "https://dl/dxvk.tar.gz"}],
                }
            )
        buf.seek(0)
        return _FakeResp(raw=buf)

    monkeypatch.setattr(req_mod, "get", _good_archive)
    pm.install_dxvk()
    assert (config.DXVK_DIR / "v2.99" / "x64" / "d3d11.dll").exists()
    assert (prefix_dir / "drive_c" / "windows" / "system32" / "d3d11.dll").read_bytes() == b"dll-content"
    assert list(config.DXVK_DIR.glob(".dxvk-*")) == []


def test_delete_prefix_keeps_folder_when_metadata_corrupted():
    prefix_dir = config.PREFIXES_DIR / "p1"
    prefix_dir.mkdir(parents=True)
    config.PREFIXES_DATA.write_text("{broken", encoding="utf-8")

    with pytest.raises(RuntimeError, match="corrupted"):
        PrefixManager("p1").delete_prefix()
    assert prefix_dir.is_dir()


def test_rename_prefix_rolls_back_everything_when_game_update_fails(monkeypatch):
    old_dir = config.PREFIXES_DIR / "ref-old"
    old_dir.mkdir(parents=True)
    original = {"ref-old": {"name": "ref-old", "path": str(old_dir), "runner": "/r", "type": "wine"}}
    _write_prefixes(original)

    def _fail(old_name, new_name):
        raise OSError("disk full")

    monkeypatch.setattr(GameManager, "update_prefix_references", staticmethod(_fail))

    pm = PrefixManager("ref-old")
    assert pm.rename_prefix("ref-new") is False
    assert old_dir.is_dir()
    assert not (config.PREFIXES_DIR / "ref-new").exists()
    assert PrefixManager.get_prefix_json() == original
    assert pm.name == "ref-old"
    assert pm.prefix_path == old_dir

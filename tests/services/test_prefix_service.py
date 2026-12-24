import json
import pytest

from core import config
from core.launchers.launcher_wine_game import LauncherWineGame
from core.prefix_manager import PrefixManager
from services.desktop_service import DesktopService
from services.prefix_service import PrefixService
from services.task_queue import TaskQueue


def _make_fake_runners(tmp_path):
    wine_runner = tmp_path / "runners" / "wine-10"
    (wine_runner / "bin").mkdir(parents=True)
    (wine_runner / "bin" / "wine").touch()

    proton_runner = tmp_path / "runners" / "GE-Proton9-20"
    proton_runner.mkdir(parents=True)
    (proton_runner / "proton").touch()
    return wine_runner, proton_runner


def test_prefix_service_plan_create_order_descriptions_and_rejects(qapp, tmp_path, monkeypatch):
    wine_runner, proton_runner = _make_fake_runners(tmp_path)
    monkeypatch.setattr("core.system_utils.SystemUtils.get_tool_path", lambda t: f"/usr/bin/{t}")
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", lambda: (2560, 1440))

    # Wine 组合：创建 -> codecs -> winetricks -> fonts -> dpi -> wayland -> dxvk
    q_wine = TaskQueue()
    mgr = PrefixService.plan_create(
        {
            "name": "vn-wine",
            "runner_path": str(wine_runner),
            "codecs": "lavfilters",
            "winetricks": "quartz",
            "fonts": "/usr/share/fonts/jp",
            "dpi": True,
            "wayland": True,
            "32bit": False,
        },
        q_wine,
    )
    assert mgr is not None
    assert mgr.type == "wine"
    descs = [item["desc"] for item in q_wine._queue]
    assert descs == [
        "Initializing prefix vn-wine (wineboot)",
        "Installing codecs: lavfilters",
        "Installing winetricks: quartz",
        "Configuring Chinese and Japanese fonts...",
        "Setting prefix DPI to 168",
        "Enabling Wayland driver",
        "Downloading and Installing DXVK",
    ]

    # Proton 组合（无 dxvk，不勾选 32 位）
    q_proton = TaskQueue()
    mgr_p = PrefixService.plan_create(
        {
            "name": "vn-proton",
            "runner_path": str(proton_runner),
            "codecs": "",
            "winetricks": "",
            "dpi": True,
            "wayland": False,
            "32bit": False,
        },
        q_proton,
    )
    assert mgr_p is not None
    assert mgr_p.type == "proton"
    assert [item["desc"] for item in q_proton._queue] == [
        "Initializing prefix vn-proton (wineboot)",
        "Setting prefix DPI to 168",
    ]

    # 拒绝重名与虚拟 prefix 名称
    config.PREFIXES_DATA.write_text(
        json.dumps({"existing": {"name": "existing", "path": "/tmp/e", "runner": str(wine_runner), "type": "wine"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="already exists"):
        PrefixService.plan_create({"name": "existing", "runner_path": str(wine_runner)}, TaskQueue())
    with pytest.raises(ValueError, match="already exists"):
        PrefixService.plan_create({"name": config.NATIVE_PREFIX_NAME, "runner_path": str(wine_runner)}, TaskQueue())


def test_prefix_service_plan_edit_diff_only_rename_errors_and_finalize(qapp, tmp_path, monkeypatch):
    wine_runner, _ = _make_fake_runners(tmp_path)
    monkeypatch.setattr("core.system_utils.SystemUtils.get_tool_path", lambda t: f"/usr/bin/{t}")
    monkeypatch.setattr("core.system_utils.SystemUtils.get_mainscreen_resolution", lambda: (2560, 1440))

    p_dir = config.PREFIXES_DIR / "p-edit"
    p_dir.mkdir(parents=True)
    p2_dir = config.PREFIXES_DIR / "p-other"
    p2_dir.mkdir(parents=True)

    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "p-edit": {
                    "name": "p-edit",
                    "path": str(p_dir),
                    "runner": str(wine_runner),
                    "type": "wine",
                    "fonts": True,
                    "dpi": True,
                    "wayland": False,
                    "update_date": "2020-01-01 00:00:00",
                },
                "p-other": {
                    "name": "p-other",
                    "path": str(p2_dir),
                    "runner": str(wine_runner),
                    "type": "wine",
                },
            }
        ),
        encoding="utf-8",
    )

    mgr = PrefixManager("p-edit")

    # 改名冲突抛 ValueError
    with pytest.raises(ValueError, match="already exists"):
        PrefixService.plan_edit(
            mgr,
            {"name": "p-other", "codecs": "", "winetricks": "", "dpi": True, "wayland": False},
            TaskQueue(),
        )

    # 仅改名、其余未变（且未传 fonts）：无任务且允许完成
    q_none = TaskQueue()
    has_tasks = PrefixService.plan_edit(
        mgr,
        {
            "name": "p-renamed",
            "codecs": "",
            "winetricks": "",
            "dpi": True,
            "wayland": False,
        },
        q_none,
    )
    assert has_tasks is False
    assert q_none._queue == []
    PrefixService.finalize_edit(mgr)
    saved = PrefixManager.get_prefix_info("p-renamed")
    assert saved is not None
    assert saved["update_date"] != "2020-01-01 00:00:00"

    # 变更 dpi(T->F)、wayland(F->T)、新增 codecs、显式重新应用 fonts（含空串）：入队且改写字段
    q_diff = TaskQueue()
    has_tasks2 = PrefixService.plan_edit(
        mgr,
        {
            "name": "p-renamed",
            "codecs": "lavfilters",
            "winetricks": "",
            "fonts": "",
            "dpi": False,
            "wayland": True,
        },
        q_diff,
    )
    assert has_tasks2 is True
    assert mgr.dpi is False
    assert mgr.wayland_driver is True
    assert [item["desc"] for item in q_diff._queue] == [
        "Installing codecs: lavfilters",
        "Configuring Chinese and Japanese fonts...",
        "Setting prefix DPI to 96",
        "Enabling Wayland driver",
    ]

    # 目录不存在抛 ValueError
    missing_dir = config.PREFIXES_DIR / "p-renamed"
    if missing_dir.exists():
        missing_dir.rmdir()
    with pytest.raises(ValueError, match="Prefix Path does not exist"):
        PrefixService.plan_edit(mgr, {"name": "p-renamed"}, TaskQueue())


def test_prefix_service_finalize_error_and_utility_wrappers(tmp_path, monkeypatch):
    mgr = PrefixManager("ghost")

    def _boom_save():
        raise RuntimeError("disk full")

    monkeypatch.setattr(mgr, "_save_metadata", _boom_save)
    with pytest.raises(RuntimeError, match="disk full"):
        PrefixService.finalize_edit(mgr)

    monkeypatch.setattr(PrefixManager, "delete_prefix", lambda self: (_ for _ in ()).throw(OSError("perm denied")))
    with pytest.raises(RuntimeError, match="perm denied"):
        PrefixService.delete("ghost")

    tool_calls = []
    monkeypatch.setattr(LauncherWineGame, "run_in_prefix", lambda self, t, p: tool_calls.append((t, p)))
    PrefixService.run_tool("p1", "regedit")
    assert tool_calls == [("regedit", "p1")]

    monkeypatch.setattr(LauncherWineGame, "open_terminal", lambda self, p: False)
    with pytest.raises(RuntimeError, match="terminal"):
        PrefixService.open_terminal("p1")

    browsed = []
    monkeypatch.setattr(DesktopService, "browse_files", lambda path: browsed.append(path))
    PrefixService.browse("p1")
    assert browsed == [str(config.PREFIXES_DIR / "p1")]

import json
import shutil

from core.importing.local_meta import LocalMetaStore
from core.model.game_card import GameCard, GameScope, Pc98Settings, RtUpscaler


def test_local_meta_save_and_relocate_across_mount_points(tmp_path):
    usb_mount_1 = tmp_path / "mount1" / "Clannad"
    bin_dir = usb_mount_1 / "bin"
    bin_dir.mkdir(parents=True)
    exe_file = bin_dir / "clannad.exe"
    exe_file.write_bytes(b"MZ")

    assets_dir = tmp_path / "external_assets"
    assets_dir.mkdir()
    cover_src = assets_dir / "orig_cover.png"
    cover_src.write_bytes(b"PNG_COVER")
    layout_src = assets_dir / "orig_layout.jpg"
    layout_src.write_bytes(b"JPG_LAYOUT")

    card = GameCard(
        name="CLANNAD",
        path=str(exe_file),
        prefix="proton-default",
        vndb="v4",
        ogtitle="クラナド",
        cover_path=str(cover_src),
        layout_path=str(layout_src),
        envvar={"LANG": "ja_JP.UTF-8"},
        dlloverride={"quartz": "n,b"},
        gamescope=GameScope(enabled="true", parameters="-w 1920 -h 1080"),
        rtUpscaler=RtUpscaler(enabled="false", parameters=""),
        pc98=Pc98Settings(model="PC-9821"),
        umu_gameid="umu-1234",
        umu_store="steam",
        arguments="--windowed",
        pre_launch_args="gamemoderun",
        disable_network=True,
        status="playing",
        tags=["Pure", "Drama"],
        developers=["Key"],
        pre_launch_script="/home/user/private_pre.sh",
        exit_script="/home/user/private_exit.sh",
        registry_path="/home/user/private.reg",
    )

    meta_file = LocalMetaStore.save(
        usb_mount_1,
        card,
        prefix_info={"name": "proton-default", "path": "/home/user/.vnmanager/p", "runner": "/runners/GE-Proton10-34", "type": "proton"},
    )
    assert meta_file == usb_mount_1.resolve() / ".vnmanager" / "meta.json"
    assert meta_file.is_file()

    raw = json.loads(meta_file.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["path"] == "bin/clannad.exe"
    assert raw["cover_path"] == "cover.png"
    assert raw["layout_path"] == "layout.jpg"
    assert "pre_launch_script" not in raw
    assert "exit_script" not in raw
    assert "registry_path" not in raw
    assert raw["prefix_info"]["runner"] == "GE-Proton10-34"
    assert raw["prefix_info"]["path"] == ""

    # 模拟移动硬盘迁移到新的挂载点目录
    usb_mount_2 = tmp_path / "mount2" / "Clannad"
    shutil.move(str(usb_mount_1), str(usb_mount_2))

    loaded = LocalMetaStore.load(usb_mount_2)
    assert loaded is not None
    assert loaded["name"] == "CLANNAD"
    assert loaded["vndb"] == "v4"
    assert loaded["ogtitle"] == "クラナド"
    assert loaded["path"] == str((usb_mount_2 / "bin" / "clannad.exe").resolve())
    assert loaded["cover_path"] == str((usb_mount_2 / ".vnmanager" / "cover.png").resolve())
    assert loaded["layout_path"] == str((usb_mount_2 / ".vnmanager" / "layout.jpg").resolve())
    assert loaded["status"] == "playing"
    assert loaded["tags"] == ["Pure", "Drama"]
    assert loaded["developers"] == ["Key"]
    assert loaded["umu-gameid"] == "umu-1234"
    assert loaded["disable_network"] is True
    assert loaded["gamescope"]["enabled"] == "true"


def test_local_meta_blocks_path_traversal_and_handles_corrupt_files(tmp_path):
    outside_secret = tmp_path / "secret.txt"
    outside_secret.write_text("secret", encoding="utf-8")

    game_dir = tmp_path / "GameRoot"
    meta_dir = game_dir / ".vnmanager"
    meta_dir.mkdir(parents=True)

    # 路径穿越或绝对路径必须被拦截为空字符串
    (meta_dir / "meta.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "Evil",
                "path": "../secret.txt",
                "cover_path": str(outside_secret),
                "layout_path": "../../secret.txt",
            }
        ),
        encoding="utf-8",
    )

    loaded = LocalMetaStore.load(game_dir)
    assert loaded is not None
    assert loaded["path"] == ""
    assert loaded["cover_path"] == ""
    assert loaded["layout_path"] == ""

    # 损坏的 JSON 或缺失目录安全返回 None
    (meta_dir / "meta.json").write_text("{broken json", encoding="utf-8")
    assert LocalMetaStore.load(game_dir) is None
    assert LocalMetaStore.load(tmp_path / "NonExistent") is None


def test_local_meta_fallback_to_legacy_lvnm_and_prefer_vnmanager(tmp_path):
    game_dir = tmp_path / "LegacyGame"
    game_dir.mkdir()
    exe_file = game_dir / "game.exe"
    exe_file.write_bytes(b"MZ")

    legacy_dir = game_dir / ".lvnm"
    legacy_dir.mkdir()
    legacy_cover = legacy_dir / "cover.png"
    legacy_cover.write_bytes(b"OLD_COVER")
    (legacy_dir / "meta.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "Legacy Title",
                "path": "game.exe",
                "cover_path": "cover.png",
                "label": "Completed",
            }
        ),
        encoding="utf-8",
    )

    loaded_legacy = LocalMetaStore.load(game_dir)
    assert loaded_legacy is not None
    assert loaded_legacy["name"] == "Legacy Title"
    assert loaded_legacy["tags"] == ["Completed"]
    assert loaded_legacy["cover_path"] == str(legacy_cover.resolve())

    # 写入新目录后优先读取 .vnmanager/meta.json
    new_dir = game_dir / ".vnmanager"
    new_dir.mkdir()
    (new_dir / "meta.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "New Title",
                "path": "game.exe",
                "status": "completed",
                "tags": ["Drama"],
                "developers": ["Studio"],
            }
        ),
        encoding="utf-8",
    )

    loaded_new = LocalMetaStore.load(game_dir)
    assert loaded_new is not None
    assert loaded_new["name"] == "New Title"
    assert loaded_new["status"] == "completed"
    assert loaded_new["tags"] == ["Drama"]
    assert loaded_new["developers"] == ["Studio"]

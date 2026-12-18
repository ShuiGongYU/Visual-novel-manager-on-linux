import json

from core import config
from core.importing.local_meta import LocalMetaStore
from core.importing.models import EnvironmentMode, GameSource, ScanItemStatus
from core.importing.scanners import ConfigBundleScanner, LocalFolderScanner, SinglePathScanner
from core.model.game_card import GameCard


def test_local_folder_scanner_bfs_depth_exclusions_and_meta(tmp_path):
    lib_root = tmp_path / "GalLibrary"
    lib_root.mkdir()

    # 顶层干扰运行库安装包不应截断根目录扫描
    (lib_root / "vcredist_x64.exe").write_bytes(b"MZ")

    # 1 层游戏目录（带 .vnmanager/meta.json，且内含子目录不应被继续深入）
    game1 = lib_root / "[汉化组] Clannad (v1.0)"
    game1.mkdir()
    exe1 = game1 / "clannad.exe"
    exe1.write_bytes(b"MZ")
    nested_in_game1 = game1 / "extra_tool"
    nested_in_game1.mkdir()
    (nested_in_game1 / "tool.exe").write_bytes(b"MZ")
    LocalMetaStore.save(game1, GameCard(name="CLANNAD 元信息", path=str(exe1), prefix="", vndb="v4"))

    # 2 层嵌套游戏目录（分类文件夹 -> 游戏目录）
    category = lib_root / "Key"
    category.mkdir()
    game2 = category / "Kanon"
    game2.mkdir()
    (game2 / "kanon.exe").write_bytes(b"MZ")

    # 排除名单目录与子源目录
    excluded_dir = lib_root / "Excluded"
    excluded_dir.mkdir()
    (excluded_dir / "ignored.exe").write_bytes(b"MZ")

    sub_source_dir = lib_root / "SubSource"
    sub_source_dir.mkdir()
    (sub_source_dir / "sub.exe").write_bytes(b"MZ")

    # 准备 default_prefix 以验证自动复用规划
    config.PREFIXES_DATA.write_text(
        json.dumps(
            {
                "default-wine": {
                    "name": "default-wine",
                    "path": str(config.PREFIXES_DIR / "default-wine"),
                    "runner": str(config.WINE_RUNNERS_DIR / "wine-10"),
                    "type": "wine",
                }
            }
        ),
        encoding="utf-8",
    )

    source = GameSource(
        id="src-gal",
        name="GalLibrary",
        path=str(lib_root),
        scan_subfolders=True,
        dont_scan_paths=[str(excluded_dir)],
        default_prefix="default-wine",
    )

    candidates = LocalFolderScanner.scan(source, sub_source_paths={str(sub_source_dir)})
    found_names = {c.clean_name for c in candidates}
    assert found_names == {"CLANNAD 元信息", "Kanon"}

    c1 = next(c for c in candidates if c.clean_name == "CLANNAD 元信息")
    assert c1.local_meta_loaded is True
    assert c1.vndb_id == "v4"
    assert c1.environment is not None
    assert c1.environment.mode == EnvironmentMode.REUSE_EXISTING
    assert c1.environment.prefix_name == "default-wine"

    # scan_subfolders=False 时仅扫描直接子目录，不递归 2 层 Key/Kanon
    shallow_source = GameSource(
        id="src-shallow",
        name="Shallow",
        path=str(lib_root),
        scan_subfolders=False,
        dont_scan_paths=[str(excluded_dir)],
        default_prefix="",
    )
    shallow_candidates = LocalFolderScanner.scan(shallow_source, sub_source_paths={str(sub_source_dir)})
    assert {c.clean_name for c in shallow_candidates} == {"CLANNAD 元信息"}
    assert shallow_candidates[0].environment is None


def test_local_folder_scanner_handles_unmounted_path_and_permission_error(tmp_path, monkeypatch):
    unmounted = GameSource(id="usb", name="USB", path=str(tmp_path / "unmounted_drive"))
    assert LocalFolderScanner.scan(unmounted) == []
    candidates, issues = LocalFolderScanner.scan_with_issues(unmounted)
    assert candidates == []
    assert len(issues) == 1
    assert issues[0].status == ScanItemStatus.FAILED

    # 模拟子目录无读取权限
    root = tmp_path / "ProtectedRoot"
    root.mkdir()
    locked_dir = root / "Locked"
    locked_dir.mkdir()
    ok_dir = root / "OkGame"
    ok_dir.mkdir()
    (ok_dir / "ok.exe").write_bytes(b"MZ")

    real_listdir = __import__("os").listdir

    def fake_listdir(path):
        if str(path) == str(locked_dir):
            raise PermissionError("Permission denied")
        return real_listdir(path)

    monkeypatch.setattr("core.importing.scanners.folder_scanner.os.listdir", fake_listdir)
    candidates, issues = LocalFolderScanner.scan_with_issues(GameSource(id="p", name="P", path=str(root)))
    assert [c.clean_name for c in candidates] == ["OkGame"]
    assert any(item.status == ScanItemStatus.FAILED and str(locked_dir) in item.path for item in issues)


def test_single_path_scanner_supports_file_dir_and_errors(tmp_path):
    game_dir = tmp_path / "[Brand] Air (v1.0)"
    game_dir.mkdir()
    main_exe = game_dir / "air.exe"
    main_exe.write_bytes(b"MZ")
    alt_exe = game_dir / "launch.exe"
    alt_exe.write_bytes(b"MZ")

    # 传入文件
    c_file, err = SinglePathScanner.scan(alt_exe)
    assert err == ""
    assert c_file is not None
    assert c_file.executable_path == str(alt_exe.resolve())
    assert c_file.clean_name == "Air"

    # 传入目录
    c_dir, err = SinglePathScanner.scan(game_dir)
    assert err == ""
    assert c_dir is not None
    assert c_dir.executable_path == str(main_exe.resolve())

    # 缺失路径与空目录
    empty_dir = tmp_path / "EmptyDir"
    empty_dir.mkdir()
    assert SinglePathScanner.scan(empty_dir)[0] is None
    assert SinglePathScanner.scan(tmp_path / "Missing")[0] is None


def test_config_bundle_scanner_integrates_parser_and_env_plan(tmp_path):
    bundle_file = tmp_path / "game_bundle.json"
    bundle_file.write_text(
        json.dumps(
            {
                "game": {
                    "name": "MinoriGame",
                    "prefix": "protonge1034",
                    "vndb": "v100",
                    "pre_launch_script": "/tmp/custom.sh",
                },
                "prefix": {
                    "name": "protonge1034",
                    "type": "proton",
                    "runner": "GE-Proton10-34",
                    "codecs": "",
                },
            }
        ),
        encoding="utf-8",
    )

    candidate, err = ConfigBundleScanner.scan(bundle_file)
    assert err == ""
    assert candidate is not None
    assert candidate.clean_name == "MinoriGame"
    assert candidate.vndb_id == "v100"
    assert candidate.environment is not None
    assert candidate.environment.mode == EnvironmentMode.CREATE_FROM_BUNDLE
    assert candidate.environment.runner_installed is False
    assert len(candidate.risk_warnings) == 1

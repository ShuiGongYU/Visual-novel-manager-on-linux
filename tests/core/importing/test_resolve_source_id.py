from core.importing import GameSource, resolve_source_id


def test_resolve_source_id_longest_prefix_and_nested(tmp_path):
    root_dir = tmp_path / "games"
    nested_dir = root_dir / "jp"
    other_dir = tmp_path / "games2"

    sources = [
        GameSource(id="root", name="Root", path=str(root_dir)),
        GameSource(id="jp", name="JP", path=str(nested_dir) + "/"),
        GameSource(id="other", name="Other", path=str(other_dir)),
    ]

    assert resolve_source_id(str(nested_dir / "clannad" / "clannad.exe"), sources) == "jp"
    assert resolve_source_id(str(root_dir / "sub" / "game.exe"), sources) == "root"
    assert resolve_source_id(str(root_dir / "jp" / ".." / "other" / "a.exe"), sources) == "root"
    assert resolve_source_id(str(other_dir / "b.exe"), sources) == "other"


def test_resolve_source_id_boundary_and_unmatched(tmp_path):
    sources = [
        GameSource(id="vn", name="VN", path=str(tmp_path / "vn")),
        GameSource(id="empty_path", name="Empty", path=""),
    ]

    # 相似前缀不应误匹配
    assert resolve_source_id(str(tmp_path / "vn2" / "game.exe"), sources) == ""
    assert resolve_source_id(str(tmp_path / "outside" / "game.exe"), sources) == ""
    assert resolve_source_id("", sources) == ""
    assert resolve_source_id(str(tmp_path / "vn" / "game.exe"), []) == ""

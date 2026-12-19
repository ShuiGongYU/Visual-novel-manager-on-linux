from core.fs_utils import get_fstype, has_real_permissions, parse_mountinfo


def test_parse_mountinfo_unescapes_and_extracts_fstype():
    sample = (
        "26 1 259:2 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw\n"
        "58 26 8:1 / /mnt/My\\040Drive rw,relatime - ntfs3 /dev/sda1 rw,uid=1000\n"
        "59 26 8:2 / /mnt/e2 rw - exfat /dev/sdb1 rw\n"
    )
    entries = parse_mountinfo(sample)
    assert ("/", "ext4") in entries
    assert ("/mnt/My Drive", "ntfs3") in entries
    assert ("/mnt/e2", "exfat") in entries


def test_get_fstype_and_has_real_permissions_longest_prefix_match(tmp_path):
    mountinfo = tmp_path / "mountinfo"
    e_drive = tmp_path / "mnt" / "e"
    e2_drive = tmp_path / "mnt" / "e2"
    ext_dir = tmp_path / "home" / "games"
    (e_drive / "SubGame").mkdir(parents=True)
    (e2_drive / "SubGame").mkdir(parents=True)
    ext_dir.mkdir(parents=True)

    mountinfo.write_text(
        "\n".join(
            [
                "26 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw",
                f"58 26 8:1 / {e_drive} rw - ntfs3 /dev/sda1 rw",
                f"59 26 8:2 / {e2_drive} rw - btrfs /dev/sdb1 rw",
            ]
        ),
        encoding="utf-8",
    )

    assert get_fstype(e_drive / "SubGame", mountinfo_path=mountinfo) == "ntfs3"
    assert has_real_permissions(e_drive / "SubGame", mountinfo_path=mountinfo) is False

    # 不能因前缀相似将 /mnt/e2 误判到 /mnt/e
    assert get_fstype(e2_drive / "SubGame", mountinfo_path=mountinfo) == "btrfs"
    assert has_real_permissions(e2_drive / "SubGame", mountinfo_path=mountinfo) is True

    assert get_fstype(ext_dir, mountinfo_path=mountinfo) == "ext4"
    assert has_real_permissions(ext_dir, mountinfo_path=mountinfo) is True


def test_has_real_permissions_covers_no_perm_types_and_conservative_fallback(tmp_path):
    mountinfo = tmp_path / "mountinfo"
    for fs_type in ("ntfs", "ntfs3", "fuseblk", "exfat", "vfat", "msdos", "cifs", "smb3"):
        target = tmp_path / f"mnt_{fs_type}"
        target.mkdir(exist_ok=True)
        mountinfo.write_text(f"1 0 8:0 / {target} rw - {fs_type} /dev/sda1 rw\n", encoding="utf-8")
        assert has_real_permissions(target, mountinfo_path=mountinfo) is False

    # 解析失败或文件缺失时保守返回 False
    assert get_fstype(tmp_path, mountinfo_path=tmp_path / "missing_mountinfo") == ""
    assert has_real_permissions(tmp_path, mountinfo_path=tmp_path / "missing_mountinfo") is False

    bad_mountinfo = tmp_path / "bad_mountinfo"
    bad_mountinfo.write_text("malformed line without separator\n", encoding="utf-8")
    assert has_real_permissions(tmp_path, mountinfo_path=bad_mountinfo) is False

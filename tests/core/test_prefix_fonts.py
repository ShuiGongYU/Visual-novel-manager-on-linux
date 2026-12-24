import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import prefix_fonts as pf


def test_parse_fc_list_and_select_default_weight():
    # 模拟真实的 Noto CJK 可变版与静态/等宽版输出
    sample = "\n".join([
        "Noto Sans CJK JP,Noto Sans CJK JP Thin|0|false|0|0|/usr/share/fonts/noto-cjk/NotoSansCJK-VF.ttc",
        "Noto Sans CJK JP|80|true|65536|0|/usr/share/fonts/noto-cjk/NotoSansCJK-VF.ttc",
        "Noto Sans Mono CJK JP|80|false|0|0|/usr/share/fonts/noto-cjk/NotoSansMonoCJK-VF.ttc",
        "Noto Serif CJK JP|40|false|0|0|/usr/share/fonts/noto-cjk/NotoSerifCJK-VF.ttc",
        "Some Italic JP|80|false|0|100|/usr/share/fonts/other/italic.ttf",
        "Alpha Normal JP|80|false|0|0|/usr/share/fonts/other/alpha.ttf",
    ])
    entries = pf.parse_fc_list_output(sample)
    assert len(entries) == 6
    assert entries[0].is_default_normal() is False  # weight=0 过细
    assert entries[1].is_default_normal() is False  # variable=true 且 index>>16 != 0
    assert entries[2].is_default_normal() is True   # 等宽默认实例 weight=80
    assert entries[3].is_default_normal() is False  # weight=40 过细
    assert entries[4].is_default_normal() is False  # slant=100 斜体
    assert entries[5].is_default_normal() is True

    # ja_mono 选中 Noto Sans Mono CJK JP
    assert pf.select_font_for_role(entries, "ja_mono") == "Noto Sans Mono CJK JP"
    # ja_sans 首选 Noto Sans CJK JP 过细，退到正常的首选 Noto Sans Mono CJK JP
    assert pf.select_font_for_role(entries, "ja_sans") == "Noto Sans Mono CJK JP"
    # ja_serif 首选过细，先退到列表中的无衬线字体，再退到任意正常字体
    assert pf.select_font_for_role(entries, "ja_serif") == "Noto Sans Mono CJK JP"
    others = [e for e in entries if "Noto Sans Mono CJK JP" not in e.families]
    assert pf.select_font_for_role(others, "ja_serif") == "Alpha Normal JP"


def test_select_font_falls_back_to_thin_preferred_when_no_normal():
    sample = "\n".join([
        "Noto Sans CJK JP|0|false|0|0|/usr/share/fonts/NotoSansCJK-VF.ttc",
        "Noto Serif CJK JP|40|false|0|0|/usr/share/fonts/NotoSerifCJK-VF.ttc",
    ])
    entries = pf.parse_fc_list_output(sample)
    assert pf.select_font_for_role(entries, "ja_sans") == "Noto Sans CJK JP"
    assert pf.select_font_for_role(entries, "ja_serif") == "Noto Serif CJK JP"


def test_select_targets_cross_language_fallback_and_empty(monkeypatch, caplog):
    ja_only = [
        pf.FontEntry(families=("Noto Sans Mono CJK JP",), weight=80, variable=False, index=0, slant=0, file="/f/a.ttc"),
    ]
    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: ja_only if lang == "ja" else [])

    with caplog.at_level("WARNING"):
        targets = pf.select_cjk_targets()
    assert targets["ja_mono"] == "Noto Sans Mono CJK JP"
    assert targets["zh_sans"] == "Noto Sans Mono CJK JP"
    assert any("zh" in r.message.lower() or "chinese" in r.message.lower() for r in caplog.records)

    # 没有任何中日文字体
    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: [])
    assert pf.select_cjk_targets() == {}


def test_decode_reg_string_unicode_escapes():
    assert pf.decode_reg_string(r"\x9ed1\x4f53") == "黑体"
    assert pf.decode_reg_string(r"\xff2d\xff33 \x30b4\x30b7\x30c3\x30af") == "ＭＳ ゴシック"
    assert pf.decode_reg_string(r"\x41") == "A"
    assert pf.decode_reg_string(r'foo \"bar\" \\baz') == 'foo "bar" \\baz'


def test_parse_system_reg_and_user_reg(tmp_path):
    sys_reg = tmp_path / "system.reg"
    sys_reg.write_text(
        "\n".join([
            "WINE REGISTRY Version 2",
            "",
            r"[Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts] 1700000000",
            r'"MS Gothic & MS PGothic & MS UI Gothic (TrueType)"="msgothic.ttc"',
            r'"\x9ed1\x4f53 (TrueType)"="simhei.ttf"',
            r'"Arial (TrueType)"="arial.ttf"',
            "",
            r"[Software\\Microsoft\\Windows NT\\CurrentVersion\\FontSubstitutes] 1700000000",
            r'"SimSun"="ExistingFont,134"',
            r'"\x5b8b\x4f53"="DeadFont,134"',
        ]),
        encoding="utf-8",
    )
    user_reg = tmp_path / "user.reg"
    user_reg.write_text(
        "\n".join([
            "WINE REGISTRY Version 2",
            "",
            r"[Software\\Wine\\Fonts\\Replacements] 1700000000",
            r'"Meiryo"="UserChoice"',
        ]),
        encoding="utf-8",
    )

    real_fonts, substitutes = pf.read_system_fonts_registry(sys_reg)
    assert "ms gothic" in real_fonts
    assert "ms pgothic" in real_fonts
    assert "ms ui gothic" in real_fonts
    assert "黑体" in real_fonts
    assert "arial" in real_fonts
    assert substitutes["SimSun"] == "ExistingFont,134"
    assert substitutes["宋体"] == "DeadFont,134"

    replacements = pf.read_user_font_replacements(user_reg)
    assert "meiryo" in replacements


def test_compute_substitutes_respects_alias_groups_real_fonts_and_existing():
    targets = {
        "ja_mono": "Noto Sans Mono CJK JP",
        "ja_sans": "Noto Sans CJK JP",
        "ja_serif": "Noto Serif CJK JP",
        "zh_sans": "Noto Sans CJK SC",
        "zh_serif": "Noto Serif CJK SC",
    }
    # 模拟 Proton 自带微软雅黑但不带黑体
    real_fonts = {"microsoft yahei", "ms mincho"}
    existing = {
        "MS Gothic": "ExistingGood,128",
        "SimSun": "DeadMissing,134",
    }
    user_replacements = {"yu gothic"}
    known_families = {"existinggood", "noto sans mono cjk jp", "noto sans cjk jp", "noto serif cjk jp", "noto sans cjk sc", "noto serif cjk sc"}

    result = pf.compute_substitutes(
        targets,
        real_fonts=real_fonts,
        existing_substitutes=existing,
        user_replacements=user_replacements,
        known_families=known_families,
    )

    # 同一字体的其他语言名一并跳过
    for name in ("Microsoft YaHei", "微软雅黑", "MS Mincho", "ＭＳ 明朝"):
        assert name not in result
    # 自带字体不影响其他字体的映射
    for name in ("SimHei", "黑体"):
        assert result[name] == "Noto Sans CJK SC"
    assert result["MS PMincho"] == "Noto Serif CJK JP"
    # MS Gothic 已有有效映射，保留不改；同组日文名仍需补上
    assert "MS Gothic" not in result
    assert result["ＭＳ ゴシック"] == "Noto Sans Mono CJK JP"
    # Yu Gothic 在 user.reg Replacements 中，跳过
    assert "Yu Gothic" not in result
    assert result["MS PGothic"] == "Noto Sans CJK JP"
    # SimSun 指向不存在的 DeadMissing，需要更新
    assert result["SimSun"] == "Noto Serif CJK SC"
    assert result["宋体"] == "Noto Serif CJK SC"
    # 不碰西文字体
    for western in ("Arial", "Tahoma", "Segoe UI", "MS Shell Dlg"):
        assert western not in result


def test_build_reg_content_utf16le_bom():
    content = pf.build_reg_content({"MS Gothic": "Noto Sans Mono CJK JP", "黑体": "Noto Sans CJK SC"})
    raw = pf.encode_reg_bytes(content)
    assert raw.startswith(b"\xff\xfe")
    decoded = raw.decode("utf-16")
    assert "Windows Registry Editor Version 5.00" in decoded
    assert r"[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes]" in decoded
    assert '"MS Gothic"="Noto Sans Mono CJK JP"' in decoded
    assert '"黑体"="Noto Sans CJK SC"' in decoded


def test_link_fonts_recursive_spaces_quotes_empty_duplicates_and_broken_links(tmp_path):
    src = tmp_path / "src \"fonts\" dir"
    sub = src / "sub dir"
    sub.mkdir(parents=True)
    f1 = src / "Alpha Font.ttf"
    f1.write_bytes(b"ttf1")
    f2 = sub / "Beta.OTF"
    f2.write_bytes(b"otf2")
    # 子目录重名文件
    f1_dup = sub / "Alpha Font.ttf"
    f1_dup.write_bytes(b"ttf_dup")
    # 非字体文件
    (src / "readme.txt").write_text("ignore", encoding="utf-8")

    # 创建目录循环
    os.symlink(src, sub / "loop")

    target = tmp_path / "prefix" / "drive_c" / "windows" / "Fonts"
    target.mkdir(parents=True)

    # 真实文件不能被覆盖
    real_file = target / "Real.ttf"
    real_file.write_bytes(b"real")
    # 失效的字体链接应被清理
    broken_font = target / "Dead.ttf"
    os.symlink(tmp_path / "missing.ttf", broken_font)
    # 失效的非字体链接不清理
    broken_other = target / "Dead.txt"
    os.symlink(tmp_path / "missing.txt", broken_other)

    res = pf.link_fonts(src, target, is_proton=False)
    assert res.linked == 2
    assert res.cleaned_broken == 1
    assert not broken_font.is_symlink()
    assert broken_other.is_symlink()
    assert real_file.read_bytes() == b"real"
    assert (target / "Alpha Font.ttf").resolve() == f1.resolve()
    assert (target / "Beta.OTF").resolve() == f2.resolve()
    assert not (target / "readme.txt").exists()

    # 空目录警告但不报错
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    res_empty = pf.link_fonts(empty_dir, target, is_proton=False)
    assert res_empty.linked == 0
    assert res_empty.warnings


def test_link_fonts_proton_skips_usr_and_protects_runner_links(tmp_path):
    runner = tmp_path / "GE-Proton"
    runner_fonts = runner / "files" / "share" / "fonts"
    runner_fonts.mkdir(parents=True)
    builtin = runner_fonts / "msgothic.ttc"
    builtin.write_bytes(b"proton-builtin")

    target = tmp_path / "pfx" / "drive_c" / "windows" / "Fonts"
    target.mkdir(parents=True)
    os.symlink(builtin, target / "msgothic.ttc")

    old_dir = tmp_path / "old-fonts"
    old_dir.mkdir()
    old_custom = old_dir / "Custom.ttf"
    old_custom.write_bytes(b"old")
    os.symlink(old_custom, target / "Custom.ttf")

    new_dir = tmp_path / "new-fonts"
    new_dir.mkdir()
    (new_dir / "msgothic.ttc").write_bytes(b"user-override")
    new_custom = new_dir / "Custom.ttf"
    new_custom.write_bytes(b"new")

    res = pf.link_fonts(
        new_dir,
        target,
        is_proton=True,
        protected_roots=(runner,),
    )
    # Proton 自带链接受保护
    assert (target / "msgothic.ttc").resolve() == builtin.resolve()
    # 旧同名软链接可更新
    assert (target / "Custom.ttf").resolve() == new_custom.resolve()
    assert res.skipped_existing >= 1

    # 验证 /usr 下的字体被 Proton 跳过
    real_resolve = Path.resolve

    def _fake_resolve(self, *args, **kwargs):
        if self.name == "usr_font.ttf":
            return Path("/usr/share/fonts/usr_font.ttf")
        return real_resolve(self, *args, **kwargs)

    usr_src = tmp_path / "usr_src"
    usr_src.mkdir()
    (usr_src / "usr_font.ttf").write_bytes(b"x")
    orig = Path.resolve
    Path.resolve = _fake_resolve
    try:
        res_usr = pf.link_fonts(usr_src, target, is_proton=True, protected_roots=(runner,))
    finally:
        Path.resolve = orig
    assert res_usr.skipped_proton_usr == 1
    assert not (target / "usr_font.ttf").exists()


def test_query_fc_list_missing_binary_and_locale_invariant(monkeypatch):
    def _raise_missing(*args, **kwargs):
        raise FileNotFoundError("fc-list")

    monkeypatch.setattr(pf.subprocess, "run", _raise_missing)
    assert pf.query_fc_list("ja") == []

    captured = {}

    def _fake_run(cmd, env=None, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = env
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(pf.subprocess, "run", _fake_run)
    pf.query_fc_list("ja")
    assert captured["env"]["LC_ALL"] == "C.UTF-8"
    assert ":lang=ja" in captured["cmd"]


def test_apply_font_configuration_no_cjk_skips_wine(tmp_path, monkeypatch):
    pfx = tmp_path / "pfx"
    (pfx / "drive_c").mkdir(parents=True)
    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: [])
    called = []
    monkeypatch.setattr(pf, "run_cancellable_command", lambda cmd, env, **kw: called.append(cmd))
    res = pf.apply_font_configuration(
        prefix_path=pfx,
        runner_command=["wine"],
        env={},
        fonts_source_path="",
    )
    assert res.configured is False
    assert res.no_cjk_fonts is True
    assert called == []


def test_apply_font_configuration_idempotent_and_cleans_temp_reg(tmp_path, monkeypatch):
    pfx = tmp_path / "pfx"
    drive_c = pfx / "drive_c"
    drive_c.mkdir(parents=True)
    sys_reg = pfx / "system.reg"
    sys_reg.write_text("WINE REGISTRY Version 2\n", encoding="utf-8")

    entries = [
        pf.FontEntry(("Noto Sans Mono CJK JP",), 80, False, 0, 0, "/f/a.ttc"),
        pf.FontEntry(("Noto Sans CJK SC",), 80, False, 0, 0, "/f/b.ttc"),
    ]
    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: entries)
    monkeypatch.setattr(pf, "wait_prefix_idle", lambda *a, **kw: True)

    executed = []

    def _fake_regedit(cmd, env, cancel_event=None, log=None):
        reg_arg = cmd[-1]
        assert reg_arg.startswith("C:\\")
        reg_file = drive_c / reg_arg[3:]
        assert reg_file.is_file()
        data = reg_file.read_bytes()
        assert data.startswith(b"\xff\xfe")
        executed.append(list(cmd))

    monkeypatch.setattr(pf, "run_cancellable_command", _fake_regedit)
    res = pf.apply_font_configuration(
        prefix_path=pfx,
        runner_command=["umu-run"],
        env={"WINEPREFIX": str(pfx)},
        fonts_source_path="",
        is_proton=True,
    )
    assert res.configured is True
    assert res.written_count > 0
    assert len(executed) == 1
    assert executed[0][:3] == ["umu-run", "regedit", "/S"]
    # 临时 .reg 文件必须已清理
    assert list(drive_c.glob("*.reg")) == []

    # 模拟 regedit 写入后重复应用：不再启动 Wine
    lines = [
        "WINE REGISTRY Version 2",
        r"[Software\\Microsoft\\Windows NT\\CurrentVersion\\FontSubstitutes] 1700000000",
    ]
    for k, v in pf.compute_substitutes(pf.select_cjk_targets(), set(), {}, set(), set()).items():
        lines.append(f'"{k}"="{v}"')
    sys_reg.write_text("\n".join(lines) + "\n", encoding="utf-8")

    executed.clear()
    res2 = pf.apply_font_configuration(
        prefix_path=pfx,
        runner_command=["umu-run"],
        env={"WINEPREFIX": str(pfx)},
        fonts_source_path="",
        is_proton=True,
    )
    assert res2.configured is True
    assert res2.written_count == 0
    assert executed == []


def test_apply_font_configuration_timeout_regedit_failure_and_cancel(tmp_path, monkeypatch):
    pfx = tmp_path / "pfx"
    drive_c = pfx / "drive_c"
    drive_c.mkdir(parents=True)
    entries = [
        pf.FontEntry(("Noto Sans Mono CJK JP",), 80, False, 0, 0, "/f/a.ttc"),
    ]
    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: entries)

    # 等待空闲超时
    monkeypatch.setattr(pf, "wait_prefix_idle", lambda *a, **kw: False)
    with pytest.raises(RuntimeError, match="running|idle|timeout"):
        pf.apply_font_configuration(pfx, ["wine"], {}, "")

    # regedit 失败，仍清理临时文件
    monkeypatch.setattr(pf, "wait_prefix_idle", lambda *a, **kw: True)

    def _boom(cmd, env, cancel_event=None, log=None):
        raise RuntimeError("regedit failed: exit code 1")

    monkeypatch.setattr(pf, "run_cancellable_command", _boom)
    with pytest.raises(RuntimeError, match="regedit failed"):
        pf.apply_font_configuration(pfx, ["wine"], {}, "")
    assert list(drive_c.glob("*.reg")) == []

    # 取消
    ev = threading.Event()
    ev.set()
    with pytest.raises(RuntimeError, match="cancel"):
        pf.apply_font_configuration(pfx, ["wine"], {}, "", cancel_event=ev)


def test_prefix_manager_add_fonts_no_cjk_keeps_flag_false_and_continues(qapp, tmp_path, monkeypatch):
    from core.prefix_manager import PrefixManager
    from services.task_queue import TaskQueue
    import time
    from PySide6.QtCore import QCoreApplication

    mgr = PrefixManager("no-cjk-test")
    mgr.prefix_path = tmp_path / "pfx"
    mgr.prefix_path.mkdir(parents=True)
    mgr.runner_command = ["wine"]
    mgr.fonts = False

    monkeypatch.setattr(pf, "query_fc_list", lambda lang=None: [])
    saved = []
    monkeypatch.setattr(mgr, "_save_metadata", lambda: saved.append(mgr.fonts))

    q = TaskQueue()
    logs = []
    trailing = []
    done = []
    q.output.connect(logs.append)
    q.finished_all.connect(lambda: done.append(True))

    mgr.add_fonts("", executor=q)
    q.add_task(lambda logger: trailing.append(True), {}, "Trailing task")
    q.start_queue()

    deadline = time.monotonic() + 3.0
    while not done and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert done == [True]
    assert trailing == [True]
    assert mgr.fonts is False
    assert saved == []
    assert any("WARNING" in line for line in logs)

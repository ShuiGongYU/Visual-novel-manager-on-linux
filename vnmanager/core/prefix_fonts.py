from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from core.prefix_runtime import run_cancellable_command, wait_prefix_idle

logger = logging.getLogger(__name__)

FONT_EXTENSIONS = (".ttf", ".otf", ".ttc", ".fon")
REG_SUBSTITUTES_HEADER = (
    r"HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes"
)
_SYS_FONTS_SECTION = r"software\\microsoft\\windows nt\\currentversion\\fonts"
_SYS_SUBSTITUTES_SECTION = r"software\\microsoft\\windows nt\\currentversion\\fontsubstitutes"
_USER_REPLACEMENTS_SECTION = r"software\\wine\\fonts\\replacements"

# 每组为同一字体的不同语言名；Proton 只自带其中部分字体，不可跨字体合组
FONT_ALIAS_GROUPS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("MS Gothic", "ＭＳ ゴシック"), "ja_mono"),
    (("MS PGothic", "ＭＳ Ｐゴシック"), "ja_sans"),
    (("MS UI Gothic",), "ja_sans"),
    (("Meiryo", "メイリオ"), "ja_sans"),
    (("Yu Gothic", "游ゴシック"), "ja_sans"),
    (("MS Mincho", "ＭＳ 明朝"), "ja_serif"),
    (("MS PMincho", "ＭＳ Ｐ明朝"), "ja_serif"),
    (("SimHei", "黑体"), "zh_sans"),
    (("Microsoft YaHei", "微软雅黑"), "zh_sans"),
    (("SimSun", "宋体"), "zh_serif"),
    (("NSimSun", "新宋体"), "zh_serif"),
)

PREFERRED_FONTS: dict[str, tuple[str, ...]] = {
    "ja_mono": (
        "Noto Sans Mono CJK JP",
        "Source Han Mono JP",
        "Source Han Mono",
        "IPAGothic",
        "IPAexGothic",
        "VL Gothic",
        "TakaoGothic",
    ),
    "ja_sans": (
        "Noto Sans CJK JP",
        "Source Han Sans JP",
        "Source Han Sans",
        "IPAPGothic",
        "IPAexGothic",
        "IPAGothic",
        "VL PGothic",
        "TakaoPGothic",
        "Noto Sans Mono CJK JP",
    ),
    "ja_serif": (
        "Noto Serif CJK JP",
        "Source Han Serif JP",
        "Source Han Serif",
        "IPAMincho",
        "IPAexMincho",
        "IPAPMincho",
        "TakaoMincho",
        "Noto Sans CJK JP",
        "Noto Sans Mono CJK JP",
    ),
    "zh_sans": (
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "Source Han Sans CN",
        "Source Han Sans",
        "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei",
        "Noto Sans Mono CJK SC",
        "Droid Sans Fallback",
    ),
    "zh_serif": (
        "Noto Serif CJK SC",
        "Source Han Serif SC",
        "Source Han Serif CN",
        "Source Han Serif",
        "Noto Sans CJK SC",
        "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei",
        "Noto Sans Mono CJK SC",
    ),
}

_FONT_TYPE_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")
_REG_HEX_ESCAPE_RE = re.compile(r"\\x([0-9a-fA-F]{1,4})")
_REG_KV_RE = re.compile(r'^"((?:\\.|[^"\\])*)"\s*=\s*"((?:\\.|[^"\\])*)"')
_REG_SECTION_RE = re.compile(r"^\[([^\]]+)\]")
_USR_ROOT = Path("/usr")


@dataclass(frozen=True)
class FontEntry:
    families: tuple[str, ...]
    weight: int
    variable: bool
    index: int
    slant: int
    file: str

    def is_default_instance(self) -> bool:
        return (self.index >> 16) == 0

    def is_default_normal(self) -> bool:
        return (
            not self.variable
            and self.is_default_instance()
            and 75 <= self.weight <= 100
            and self.slant == 0
        )


@dataclass
class LinkResult:
    linked: int = 0
    skipped_existing: int = 0
    skipped_proton_usr: int = 0
    cleaned_broken: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class FontConfigResult:
    configured: bool
    no_cjk_fonts: bool = False
    written_count: int = 0
    link_result: Optional[LinkResult] = None
    warnings: list[str] = field(default_factory=list)


def _emit(log: Optional[Callable[[str], None]], message: str, level: int = logging.INFO) -> None:
    logger.log(level, "%s", message)
    if log is not None:
        log(message)


def _check_cancel(cancel_event: Optional[threading.Event]) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Operation cancelled.")


def _parse_int(raw: str, default: int) -> int:
    try:
        return int(raw.strip())
    except (TypeError, ValueError):
        return default


def parse_fc_list_output(output: str) -> list[FontEntry]:
    """解析 fc-list -f 输出行，保留全部多语言 family 名称。"""
    entries: list[FontEntry] = []
    for line in (output or "").splitlines():
        parts = line.split("|", 5)
        if len(parts) < 6:
            continue
        raw_families, raw_weight, raw_var, raw_index, raw_slant, raw_file = parts
        families = tuple(name.strip() for name in raw_families.split(",") if name.strip())
        if not families:
            continue
        entries.append(
            FontEntry(
                families=families,
                weight=_parse_int(raw_weight, -1),
                variable=raw_var.strip().lower() == "true",
                index=_parse_int(raw_index, 0),
                slant=_parse_int(raw_slant, 0),
                file=raw_file.strip(),
            )
        )
    return entries


def query_fc_list(lang: Optional[str] = None) -> list[FontEntry]:
    """用固定 UTF-8 locale 调用 fc-list，避免系统语言影响查询结果。"""
    cmd = ["fc-list"]
    if lang:
        cmd.append(f":lang={lang}")
    cmd.extend(["-f", r"%{family}|%{weight}|%{variable}|%{index}|%{slant}|%{file}\n"])
    env = dict(os.environ)
    env["LC_ALL"] = "C.UTF-8"
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            errors="replace",
            env=env,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("fc-list query failed for lang=%s: %s", lang or "all", exc)
        return []
    if result.returncode != 0:
        logger.warning("fc-list exited with code %s for lang=%s", result.returncode, lang or "all")
        return []
    return parse_fc_list_output(result.stdout)


def query_all_font_families() -> set[str]:
    """查询系统当前可见的全部字体家族名（小写）。"""
    return {name.lower() for entry in query_fc_list() for name in entry.families}


def _entry_has_family(entry: FontEntry, target_lower: str) -> bool:
    return any(name.lower() == target_lower for name in entry.families)


def select_font_for_role(entries: Sequence[FontEntry], role: str) -> str:
    """按 正常首选 -> 任意正常 -> 过细首选 的确定顺序为角色挑选字体。"""
    if not entries:
        return ""
    preferred = PREFERRED_FONTS.get(role, ())

    for candidate in preferred:
        low = candidate.lower()
        if any(e.is_default_normal() and _entry_has_family(e, low) for e in entries):
            return candidate

    normal_names: dict[str, str] = {}
    for entry in entries:
        if not entry.is_default_normal():
            continue
        for name in entry.families:
            low = name.lower()
            if low not in normal_names or name < normal_names[low]:
                normal_names[low] = name
    if normal_names:
        best_key = min(normal_names.keys())
        return normal_names[best_key]

    # 没有正常字重时才回退到过细的默认实例首选字体
    for candidate in preferred:
        low = candidate.lower()
        if any(e.is_default_instance() and e.slant == 0 and _entry_has_family(e, low) for e in entries):
            return candidate

    return ""


def select_cjk_targets(log: Optional[Callable[[str], None]] = None) -> dict[str, str]:
    """选择中日文各角色目标字体；单一语言缺失时允许跨语言回退。"""
    ja_entries = query_fc_list("ja")
    zh_entries = query_fc_list("zh-cn")

    targets: dict[str, str] = {}
    for role in ("ja_mono", "ja_sans", "ja_serif"):
        picked = select_font_for_role(ja_entries, role)
        if picked:
            targets[role] = picked
    for role in ("zh_sans", "zh_serif"):
        picked = select_font_for_role(zh_entries, role)
        if picked:
            targets[role] = picked

    has_ja = any(r in targets for r in ("ja_mono", "ja_sans", "ja_serif"))
    has_zh = any(r in targets for r in ("zh_sans", "zh_serif"))
    if not has_ja and not has_zh:
        return {}

    if not has_ja and has_zh:
        fallback = targets.get("zh_sans") or targets.get("zh_serif", "")
        _emit(
            log,
            f"[WARNING] No Japanese fonts found; falling back to Chinese font '{fallback}'.",
            logging.WARNING,
        )
        targets["ja_mono"] = fallback
        targets["ja_sans"] = fallback
        targets["ja_serif"] = targets.get("zh_serif") or fallback
    elif not has_zh and has_ja:
        fallback = targets.get("ja_sans") or targets.get("ja_mono") or targets.get("ja_serif", "")
        _emit(
            log,
            f"[WARNING] No Chinese fonts found; falling back to Japanese font '{fallback}'.",
            logging.WARNING,
        )
        targets["zh_sans"] = fallback
        targets["zh_serif"] = targets.get("ja_serif") or fallback
    else:
        ja_default = targets.get("ja_sans") or targets.get("ja_mono") or targets.get("ja_serif", "")
        targets.setdefault("ja_mono", ja_default)
        targets.setdefault("ja_sans", ja_default)
        targets.setdefault("ja_serif", ja_default)
        zh_default = targets.get("zh_sans") or targets.get("zh_serif", "")
        targets.setdefault("zh_sans", zh_default)
        targets.setdefault("zh_serif", zh_default)

    return targets


def decode_reg_string(raw: str) -> str:
    """解码 Wine .reg 中的引号/反斜杠及 \\xXXXX（1~4 位十六进制）转义。"""
    if not raw:
        return ""
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "x":
                match = _REG_HEX_ESCAPE_RE.match(raw, i)
                if match:
                    out.append(chr(int(match.group(1), 16)))
                    i = match.end()
                    continue
            if nxt in ("\\", '"'):
                out.append(nxt)
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_font_value_name(value_name: str) -> list[str]:
    stripped = _FONT_TYPE_SUFFIX_RE.sub("", value_name.strip())
    return [part.strip() for part in stripped.split(" & ") if part.strip()]


def read_system_fonts_registry(system_reg: Path) -> tuple[set[str], dict[str, str]]:
    """读取 system.reg 中的真实字体名集合（小写）与现有 FontSubstitutes 映射。"""
    real_fonts: set[str] = set()
    substitutes: dict[str, str] = {}
    if not system_reg.is_file():
        return real_fonts, substitutes

    try:
        text = system_reg.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.warning("Failed to read %s: %s", system_reg, exc)
        return real_fonts, substitutes

    section = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        sec_match = _REG_SECTION_RE.match(stripped)
        if sec_match:
            section = sec_match.group(1).strip().lower()
            continue
        if section not in (_SYS_FONTS_SECTION, _SYS_SUBSTITUTES_SECTION):
            continue
        kv_match = _REG_KV_RE.match(stripped)
        if not kv_match:
            continue
        key = decode_reg_string(kv_match.group(1))
        val = decode_reg_string(kv_match.group(2))
        if section == _SYS_FONTS_SECTION:
            for font_name in _split_font_value_name(key):
                real_fonts.add(font_name.lower())
        else:
            substitutes[key] = val

    return real_fonts, substitutes


def read_user_font_replacements(user_reg: Path) -> set[str]:
    """读取 user.reg 中 Wine 已有字体替换的值名集合（小写）。"""
    replacements: set[str] = set()
    if not user_reg.is_file():
        return replacements

    try:
        text = user_reg.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.warning("Failed to read %s: %s", user_reg, exc)
        return replacements

    section = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        sec_match = _REG_SECTION_RE.match(stripped)
        if sec_match:
            section = sec_match.group(1).strip().lower()
            continue
        if section != _USER_REPLACEMENTS_SECTION:
            continue
        kv_match = _REG_KV_RE.match(stripped)
        if kv_match:
            replacements.add(decode_reg_string(kv_match.group(1)).lower())

    return replacements


def compute_substitutes(
    targets: dict[str, str],
    real_fonts: set[str],
    existing_substitutes: dict[str, str],
    user_replacements: set[str],
    known_families: set[str],
) -> dict[str, str]:
    """计算需要写入 FontSubstitutes 的条目，保留真实字体与有效已有映射。"""
    existing_lower = {k.lower(): v for k, v in existing_substitutes.items()}
    real_lower = {name.lower() for name in real_fonts}
    user_lower = {name.lower() for name in user_replacements}
    known_lower = {name.lower() for name in known_families}

    to_write: dict[str, str] = {}
    for aliases, role in FONT_ALIAS_GROUPS:
        target = targets.get(role, "")
        if not target:
            continue
        # 同组中任一名称已有真实字体时整组跳过
        if any(name.lower() in real_lower for name in aliases):
            continue
        for name in aliases:
            low = name.lower()
            if low in user_lower:
                continue
            if low in existing_lower:
                existing_target = existing_lower[low].split(",", 1)[0].strip().lower()
                if existing_target in real_lower or existing_target in known_lower:
                    continue
            to_write[name] = target

    return to_write


def _escape_reg_value(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def build_reg_content(substitutes: dict[str, str]) -> str:
    """生成 regedit /S 使用的注册表文本内容。"""
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        f"[{REG_SUBSTITUTES_HEADER}]",
    ]
    for key in sorted(substitutes.keys()):
        lines.append(f'"{_escape_reg_value(key)}"="{_escape_reg_value(substitutes[key])}"')
    return "\r\n".join(lines) + "\r\n"


def encode_reg_bytes(content: str) -> bytes:
    """编码为带 BOM 的 UTF-16LE 字节，避免 regedit 受系统 locale 影响。"""
    return b"\xff\xfe" + content.encode("utf-16-le")


def _is_under_any_root(path: Path, roots: Sequence[Path]) -> bool:
    for root in roots:
        if path == root or root in path.parents:
            return True
    return False


def _cleanup_broken_font_links(target_dir: Path, result: LinkResult) -> None:
    if not target_dir.is_dir():
        return
    try:
        entries = sorted(target_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        result.warnings.append(f"Cannot scan fonts directory '{target_dir}': {exc}")
        return
    for entry in entries:
        if entry.suffix.lower() not in FONT_EXTENSIONS:
            continue
        if entry.is_symlink() and not entry.exists():
            try:
                entry.unlink()
                result.cleaned_broken += 1
            except OSError as exc:
                result.warnings.append(f"Failed to remove broken font link '{entry}': {exc}")


def link_fonts(
    source_dir: str | Path,
    target_dir: str | Path,
    *,
    is_proton: bool = False,
    protected_roots: Iterable[Path] = (),
    cancel_event: Optional[threading.Event] = None,
    log: Optional[Callable[[str], None]] = None,
) -> LinkResult:
    """递归链接字体到容器 Fonts 目录，保护真实文件与 Proton 自带链接。"""
    result = LinkResult()
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    _cleanup_broken_font_links(target, result)

    src_root = Path(source_dir)
    if not str(source_dir or "").strip():
        return result
    if not src_root.is_dir():
        msg = f"[WARNING] Font folder does not exist or is not a directory: {src_root}"
        result.warnings.append(msg)
        _emit(log, msg, logging.WARNING)
        return result

    resolved_roots: list[Path] = []
    for root in protected_roots:
        try:
            resolved_roots.append(Path(root).resolve())
        except OSError:
            resolved_roots.append(Path(root))

    seen_names: set[str] = set()
    found_any = False

    def _on_walk_error(err: OSError) -> None:
        msg = f"[WARNING] Cannot read font folder entry: {err}"
        result.warnings.append(msg)
        _emit(log, msg, logging.WARNING)

    for dirpath, dirnames, filenames in os.walk(src_root, followlinks=False, onerror=_on_walk_error):
        dirnames.sort(key=lambda d: d.lower())
        filenames.sort(key=lambda f: f.lower())
        for filename in filenames:
            _check_cancel(cancel_event)
            if Path(filename).suffix.lower() not in FONT_EXTENSIONS:
                continue
            found_any = True
            src = Path(dirpath) / filename
            try:
                resolved_src = src.resolve()
            except OSError as exc:
                msg = f"[WARNING] Cannot resolve font file '{src}': {exc}"
                result.warnings.append(msg)
                _emit(log, msg, logging.WARNING)
                continue

            if is_proton and _is_under_any_root(resolved_src, (_USR_ROOT,)):
                result.skipped_proton_usr += 1
                continue

            if filename in seen_names:
                _emit(log, f"Skipping duplicate font '{filename}' from '{src}'.", logging.INFO)
                result.skipped_existing += 1
                continue
            seen_names.add(filename)

            dst = target / filename
            if dst.exists() and not dst.is_symlink():
                result.skipped_existing += 1
                continue

            if dst.is_symlink() and dst.exists():
                try:
                    resolved_dst = dst.resolve()
                except OSError:
                    resolved_dst = None
                if resolved_dst is not None:
                    # 指向 Proton 运行器自身的有效链接不可覆盖
                    if resolved_roots and _is_under_any_root(resolved_dst, resolved_roots):
                        result.skipped_existing += 1
                        continue
                    if resolved_dst == resolved_src:
                        result.skipped_existing += 1
                        continue
                try:
                    dst.unlink()
                except OSError as exc:
                    msg = f"[WARNING] Failed to update font link '{dst}': {exc}"
                    result.warnings.append(msg)
                    _emit(log, msg, logging.WARNING)
                    continue

            try:
                os.symlink(src, dst)
                result.linked += 1
            except OSError as exc:
                msg = f"[WARNING] Failed to link font '{src}': {exc}"
                result.warnings.append(msg)
                _emit(log, msg, logging.WARNING)

    if not found_any:
        msg = f"[WARNING] No font files found in '{src_root}'."
        result.warnings.append(msg)
        _emit(log, msg, logging.WARNING)

    return result


def apply_font_configuration(
    prefix_path: str | Path,
    runner_command: list[str],
    env: dict[str, str],
    fonts_source_path: str = "",
    *,
    is_proton: bool = False,
    runner_path: Optional[str | Path] = None,
    cancel_event: Optional[threading.Event] = None,
    log: Optional[Callable[[str], None]] = None,
) -> FontConfigResult:
    """执行字体链接与中日文字体注册表映射。"""
    _check_cancel(cancel_event)
    pfx = Path(prefix_path)
    target_dir = pfx / "drive_c" / "windows" / "Fonts"
    warnings: list[str] = []

    protected_roots: tuple[Path, ...] = (Path(runner_path),) if (is_proton and runner_path) else ()
    link_result: Optional[LinkResult] = None
    if str(fonts_source_path or "").strip():
        link_result = link_fonts(
            fonts_source_path,
            target_dir,
            is_proton=is_proton,
            protected_roots=protected_roots,
            cancel_event=cancel_event,
            log=log,
        )
        warnings.extend(link_result.warnings)
    elif target_dir.is_dir():
        tmp_res = LinkResult()
        _cleanup_broken_font_links(target_dir, tmp_res)
        warnings.extend(tmp_res.warnings)

    _check_cancel(cancel_event)
    targets = select_cjk_targets(log=log)
    if not targets:
        msg = (
            "[WARNING] No Chinese or Japanese fonts were found. "
            "Install a CJK font package or select cjkfonts in Winetricks."
        )
        warnings.append(msg)
        _emit(log, msg, logging.WARNING)
        return FontConfigResult(
            configured=False,
            no_cjk_fonts=True,
            written_count=0,
            link_result=link_result,
            warnings=warnings,
        )

    if not wait_prefix_idle(pfx, cancel_event=cancel_event):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Operation cancelled.")
        raise RuntimeError(f"Prefix '{pfx}' is still running (wait idle timeout).")

    real_fonts, existing_substitutes = read_system_fonts_registry(pfx / "system.reg")
    user_replacements = read_user_font_replacements(pfx / "user.reg")
    known_families = {name.lower() for name in targets.values()}
    if existing_substitutes:
        known_families |= query_all_font_families()

    to_write = compute_substitutes(
        targets,
        real_fonts=real_fonts,
        existing_substitutes=existing_substitutes,
        user_replacements=user_replacements,
        known_families=known_families,
    )
    if not to_write:
        _emit(log, "Font substitutes are already up to date.", logging.INFO)
        return FontConfigResult(
            configured=True,
            written_count=0,
            link_result=link_result,
            warnings=warnings,
        )

    drive_c = pfx / "drive_c"
    drive_c.mkdir(parents=True, exist_ok=True)
    reg_filename = f"vnmanager_fonts_{uuid.uuid4().hex}.reg"
    reg_path = drive_c / reg_filename
    reg_bytes = encode_reg_bytes(build_reg_content(to_write))

    try:
        reg_path.write_bytes(reg_bytes)
        cmd = list(runner_command) + ["regedit", "/S", f"C:\\{reg_filename}"]
        _emit(log, f"Applying {len(to_write)} CJK font substitute(s)...", logging.INFO)
        run_cancellable_command(cmd, env, cancel_event=cancel_event, log=log)
    finally:
        try:
            reg_path.unlink(missing_ok=True)
        except OSError as exc:
            logger.debug("Failed to remove temp reg file '%s': %s", reg_path, exc)

    return FontConfigResult(
        configured=True,
        written_count=len(to_write),
        link_result=link_result,
        warnings=warnings,
    )

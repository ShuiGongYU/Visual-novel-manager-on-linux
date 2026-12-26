"""画面增强（Gamescope / linux-rt-upscaler）参数互转、预设生成与二选一判定。"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Any, Optional

TOOL_OFF = "off"
TOOL_GAMESCOPE = "gamescope"
TOOL_UPSCALER = "upscaler"

PRESET_SHARP_FULLSCREEN = "sharp_fullscreen"
PRESET_PIXEL = "pixel"
PRESET_CUSTOM = "custom"

GAMESCOPE_SHARPNESS_MIN = 0
GAMESCOPE_SHARPNESS_MAX = 20


@dataclass(frozen=True)
class _OptSpec:
    key: str
    flags: tuple[str, ...]
    canonical: str
    kind: str  # "int" | "str" | "flag"


_GAMESCOPE_SPECS = (
    _OptSpec("outputWidth", ("-W", "--output-width"), "-W", "int"),
    _OptSpec("outputHeight", ("-H", "--output-height"), "-H", "int"),
    _OptSpec("nestedWidth", ("-w", "--nested-width"), "-w", "int"),
    _OptSpec("nestedHeight", ("-h", "--nested-height"), "-h", "int"),
    _OptSpec("fullscreen", ("-f", "--fullscreen"), "-f", "flag"),
    _OptSpec("scaler", ("-S", "--scaler"), "-S", "str"),
    _OptSpec("filter", ("-F", "--filter"), "-F", "str"),
    _OptSpec("sharpness", ("--sharpness", "--fsr-sharpness"), "--sharpness", "int"),
)

_UPSCALER_SPECS = (
    _OptSpec("model", ("-m", "--model"), "-m", "str"),
    _OptSpec("upsampler", ("-U", "--upsampler"), "-U", "str"),
    _OptSpec("cropTop", ("--crop-top",), "--crop-top", "int"),
    _OptSpec("cropBottom", ("--crop-bottom",), "--crop-bottom", "int"),
    _OptSpec("cropLeft", ("--crop-left",), "--crop-left", "int"),
    _OptSpec("cropRight", ("--crop-right",), "--crop-right", "int"),
)


@dataclass
class _Entry:
    """保留原始 token 顺序与写法，未知参数 key 为 None。"""

    key: Optional[str]
    tokens: list[str]
    value: Any = None
    flag: str = ""
    has_equals: bool = False
    value_valid: bool = True


def resolve_active_tool(
    gamescope_enabled: bool,
    upscaler_enabled: bool,
    *,
    gamescope_available: bool = True,
    upscaler_available: bool = True,
) -> str:
    """两个工具同时启用时 Gamescope 已安装则优先，否则回退 linux-rt-upscaler。"""
    if gamescope_enabled and gamescope_available:
        return TOOL_GAMESCOPE
    if upscaler_enabled and upscaler_available:
        return TOOL_UPSCALER
    return TOOL_OFF


def split_params_safe(params: str) -> tuple[list[str], bool]:
    """用 shlex.split 切分参数；引号不闭合时返回 (原始空格切分, False)。"""
    text = (params or "").strip()
    if not text:
        return [], True
    try:
        return shlex.split(text), True
    except ValueError:
        return text.split(), False


def _build_flag_index(specs: tuple[_OptSpec, ...]) -> tuple[dict[str, _OptSpec], dict[str, _OptSpec]]:
    by_flag: dict[str, _OptSpec] = {}
    by_key: dict[str, _OptSpec] = {}
    for spec in specs:
        by_key[spec.key] = spec
        for flag in spec.flags:
            by_flag[flag] = spec
    return by_flag, by_key


def _parse_int(raw: str) -> tuple[Optional[int], bool]:
    try:
        return int(raw), True
    except (TypeError, ValueError):
        return None, False


def _tokenize_entries(
    params: str,
    specs: tuple[_OptSpec, ...],
) -> tuple[Optional[list[_Entry]], bool]:
    text = (params or "").strip()
    if not text:
        return [], True
    try:
        tokens = shlex.split(text)
    except ValueError:
        return None, False

    by_flag, _ = _build_flag_index(specs)
    entries: list[_Entry] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        # `--` 之后的全部作为位置/未知参数原样保留
        if tok == "--":
            entries.append(_Entry(key=None, tokens=tokens[i:]))
            break

        spec = by_flag.get(tok)
        if spec is not None:
            if spec.kind == "flag":
                entries.append(_Entry(key=spec.key, tokens=[tok], value=True, flag=tok))
                i += 1
                continue
            if i + 1 < n:
                raw_val = tokens[i + 1]
                # 带值选项紧跟的 token 一律当作值消费，避免把类似 `-1` 误认成选项
                if spec.kind == "int":
                    val, ok = _parse_int(raw_val)
                else:
                    val, ok = raw_val, True
                entries.append(
                    _Entry(
                        key=spec.key,
                        tokens=[tok, raw_val],
                        value=val,
                        flag=tok,
                        has_equals=False,
                        value_valid=ok,
                    )
                )
                i += 2
                continue
            # 缺值选项原样记录，不丢内容
            entries.append(
                _Entry(
                    key=spec.key,
                    tokens=[tok],
                    value=None,
                    flag=tok,
                    value_valid=False,
                )
            )
            i += 1
            continue

        if tok.startswith("--") and "=" in tok:
            opt, raw_val = tok.split("=", 1)
            eq_spec = by_flag.get(opt)
            if eq_spec is not None and eq_spec.kind != "flag":
                if eq_spec.kind == "int":
                    val, ok = _parse_int(raw_val)
                else:
                    val, ok = raw_val, True
                entries.append(
                    _Entry(
                        key=eq_spec.key,
                        tokens=[tok],
                        value=val,
                        flag=opt,
                        has_equals=True,
                        value_valid=ok,
                    )
                )
                i += 1
                continue

        entries.append(_Entry(key=None, tokens=[tok]))
        i += 1

    return entries, True


def _apply_changes(
    params: str,
    specs: tuple[_OptSpec, ...],
    changes: dict[str, Any],
) -> str:
    entries, valid = _tokenize_entries(params, specs)
    if not valid or entries is None:
        return params

    _, by_key = _build_flag_index(specs)
    # 找 `--` 插入点，新加的参数插在 `--` 之前以免变成位置参数
    dd_index = next((idx for idx, e in enumerate(entries) if e.key is None and e.tokens and e.tokens[0] == "--"), len(entries))

    for key, new_val in changes.items():
        spec = by_key.get(key)
        if spec is None:
            continue

        matched_indices = [idx for idx, e in enumerate(entries) if e.key == key]
        remove = False
        formatted_val = ""
        if spec.kind == "flag":
            remove = not bool(new_val)
        elif spec.kind == "int":
            if new_val is None or new_val == "":
                remove = True
            else:
                iv = int(new_val)
                if key == "sharpness":
                    if iv < GAMESCOPE_SHARPNESS_MIN:
                        remove = True
                    else:
                        clamped = max(GAMESCOPE_SHARPNESS_MIN, min(GAMESCOPE_SHARPNESS_MAX, iv))
                        formatted_val = str(GAMESCOPE_SHARPNESS_MAX - clamped)
                elif iv <= 0:
                    remove = True
                else:
                    formatted_val = str(iv)
        else:
            sval = str(new_val or "").strip()
            if not sval:
                remove = True
            else:
                formatted_val = sval

        if remove:
            if matched_indices:
                entries = [e for e in entries if e.key != key]
                dd_index = next(
                    (idx for idx, e in enumerate(entries) if e.key is None and e.tokens and e.tokens[0] == "--"),
                    len(entries),
                )
            continue

        if matched_indices:
            last_idx = matched_indices[-1]
            target = entries[last_idx]
            flag = target.flag or spec.canonical
            if spec.kind == "flag":
                new_tokens = [flag]
            elif target.has_equals:
                new_tokens = [f"{flag}={formatted_val}"]
            else:
                new_tokens = [flag, formatted_val]
            target.tokens = new_tokens
            # 同 key 重复出现时只保留最后一个，避免前项失效后仍残留在参数串里
            drop = set(matched_indices[:-1])
            if drop:
                entries = [e for idx, e in enumerate(entries) if idx not in drop]
                dd_index = next(
                    (idx for idx, e in enumerate(entries) if e.key is None and e.tokens and e.tokens[0] == "--"),
                    len(entries),
                )
        else:
            new_tokens = [spec.canonical] if spec.kind == "flag" else [spec.canonical, formatted_val]
            entries.insert(dd_index, _Entry(key=key, tokens=new_tokens, flag=spec.canonical))
            dd_index += 1

    flat: list[str] = []
    for entry in entries:
        flat.extend(entry.tokens)
    return shlex.join(flat) if flat else ""


def _latest_values(entries: list[_Entry]) -> tuple[dict[str, Any], set[str], bool]:
    values: dict[str, Any] = {}
    present: set[str] = set()
    has_unknown = False
    for entry in entries:
        if entry.key is None:
            has_unknown = True
            continue
        present.add(entry.key)
        if entry.value_valid:
            values[entry.key] = entry.value
        else:
            values.pop(entry.key, None)
    return values, present, has_unknown


def parse_gamescope_params(params: str) -> dict[str, Any]:
    """解析 Gamescope 参数，锐度在 UI 层反转为 0 最弱、20 最强。"""
    entries, valid = _tokenize_entries(params, _GAMESCOPE_SPECS)
    result: dict[str, Any] = {
        "valid": valid,
        "preset": PRESET_CUSTOM,
        "outputWidth": 0,
        "outputHeight": 0,
        "nestedWidth": 0,
        "nestedHeight": 0,
        "fullscreen": False,
        "scaler": "",
        "filter": "",
        "sharpness": -1,
    }
    if not valid or entries is None:
        return result

    values, present, has_unknown = _latest_values(entries)

    for key in ("outputWidth", "outputHeight", "nestedWidth", "nestedHeight"):
        val = values.get(key)
        if isinstance(val, int) and val > 0:
            result[key] = val

    result["fullscreen"] = bool(values.get("fullscreen", False))

    scaler = values.get("scaler")
    if isinstance(scaler, str):
        result["scaler"] = scaler

    flt = values.get("filter")
    if isinstance(flt, str):
        result["filter"] = flt

    sharp = values.get("sharpness")
    if isinstance(sharp, int) and GAMESCOPE_SHARPNESS_MIN <= sharp <= GAMESCOPE_SHARPNESS_MAX:
        result["sharpness"] = GAMESCOPE_SHARPNESS_MAX - sharp

    if not has_unknown:
        has_valid_output = result["outputWidth"] > 0 and result["outputHeight"] > 0
        if (
            present == {"outputWidth", "outputHeight", "fullscreen", "filter"}
            and has_valid_output
            and result["fullscreen"]
        ):
            result["preset"] = {"fsr": PRESET_SHARP_FULLSCREEN, "pixel": PRESET_PIXEL}.get(
                result["filter"], PRESET_CUSTOM
            )

    return result


def parse_upscaler_params(params: str) -> dict[str, Any]:
    """解析 linux-rt-upscaler 参数。"""
    entries, valid = _tokenize_entries(params, _UPSCALER_SPECS)
    result: dict[str, Any] = {
        "valid": valid,
        "preset": PRESET_CUSTOM,
        "model": "",
        "upsampler": "",
        "cropTop": 0,
        "cropBottom": 0,
        "cropLeft": 0,
        "cropRight": 0,
    }
    if not valid or entries is None:
        return result

    values, present, has_unknown = _latest_values(entries)

    model = values.get("model")
    if isinstance(model, str):
        result["model"] = model

    upsampler = values.get("upsampler")
    if isinstance(upsampler, str):
        result["upsampler"] = upsampler

    for key in ("cropTop", "cropBottom", "cropLeft", "cropRight"):
        val = values.get(key)
        if isinstance(val, int) and val > 0:
            result[key] = val

    if not has_unknown and present == {"model", "upsampler"}:
        if result["model"] == "fast" and result["upsampler"] == "lanczos":
            result["preset"] = PRESET_SHARP_FULLSCREEN

    return result


def update_gamescope_params(params: str, changes: dict[str, Any]) -> str:
    """只改 changes 指定的 Gamescope 参数，其余参数及顺序原样保留。"""
    return _apply_changes(params, _GAMESCOPE_SPECS, changes)


def update_upscaler_params(params: str, changes: dict[str, Any]) -> str:
    """只改 changes 指定的 linux-rt-upscaler 参数，其余参数及顺序原样保留。"""
    return _apply_changes(params, _UPSCALER_SPECS, changes)


def build_preset_params(
    tool: str,
    preset: str,
    resolution: Optional[tuple[int, int]] = None,
) -> Optional[str]:
    """生成预设参数；Gamescope 需要有效的主显示器分辨率，取不到返回 None。"""
    if tool == TOOL_GAMESCOPE:
        if (
            not resolution
            or len(resolution) != 2
            or not isinstance(resolution[0], int)
            or not isinstance(resolution[1], int)
            or resolution[0] <= 0
            or resolution[1] <= 0
        ):
            return None
        width, height = resolution
        if preset == PRESET_SHARP_FULLSCREEN:
            return f"-W {width} -H {height} -f -F fsr"
        if preset == PRESET_PIXEL:
            return f"-W {width} -H {height} -f -F pixel"
        return None
    if tool == TOOL_UPSCALER:
        if preset == PRESET_SHARP_FULLSCREEN:
            return "-m fast -U lanczos"
        return None
    return None

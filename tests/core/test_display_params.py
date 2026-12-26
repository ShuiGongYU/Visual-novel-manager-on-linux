import shutil
from unittest.mock import MagicMock

import pytest

from core.display_params import (
    PRESET_CUSTOM,
    PRESET_PIXEL,
    PRESET_SHARP_FULLSCREEN,
    TOOL_GAMESCOPE,
    TOOL_OFF,
    TOOL_UPSCALER,
    build_preset_params,
    parse_gamescope_params,
    parse_upscaler_params,
    resolve_active_tool,
    split_params_safe,
    update_gamescope_params,
    update_upscaler_params,
)
from core.launchers.launcher_wine_game import LauncherWineGame
from core.model.game_card import GameCard, GameScope, RtUpscaler


def test_resolve_active_tool_priority_and_availability():
    assert resolve_active_tool(False, False) == TOOL_OFF
    assert resolve_active_tool(True, False, gamescope_available=True) == TOOL_GAMESCOPE
    assert resolve_active_tool(True, False, gamescope_available=False) == TOOL_OFF
    assert resolve_active_tool(False, True, upscaler_available=True) == TOOL_UPSCALER
    assert resolve_active_tool(False, True, upscaler_available=False) == TOOL_OFF
    # 双开时 Gamescope 已安装优先，否则回退 upscaler
    assert resolve_active_tool(True, True, gamescope_available=True, upscaler_available=True) == TOOL_GAMESCOPE
    assert resolve_active_tool(True, True, gamescope_available=False, upscaler_available=True) == TOOL_UPSCALER
    assert resolve_active_tool(True, True, gamescope_available=False, upscaler_available=False) == TOOL_OFF


def test_gamescope_parse_update_roundtrip_and_unknown_order():
    raw = "--hdr-enabled -W 1920 --filter=fsr --cursor '/tmp/my cursor.png' --sharpness 4 -- -custom-arg"
    parsed = parse_gamescope_params(raw)
    assert parsed["valid"] is True
    assert parsed["outputWidth"] == 1920
    assert parsed["filter"] == "fsr"
    assert parsed["sharpness"] == 16  # 20 - 4
    assert parsed["preset"] == PRESET_CUSTOM

    updated = update_gamescope_params(raw, {"outputHeight": 1080, "filter": "nis", "sharpness": 12})
    assert "--hdr-enabled" in updated
    assert "--filter=nis" in updated
    assert "--cursor '/tmp/my cursor.png'" in updated
    assert "--sharpness 8" in updated  # 20 - 12
    assert updated.index("--hdr-enabled") < updated.index("-W 1920")
    assert updated.index("--cursor") < updated.index("--sharpness")
    assert updated.endswith("-- -custom-arg")
    # 新加的 -H 插在 `--` 之前
    assert updated.index("-H 1080") < updated.index("-- -custom-arg")

    reparsed = parse_gamescope_params(updated)
    assert reparsed["outputWidth"] == 1920
    assert reparsed["outputHeight"] == 1080
    assert reparsed["filter"] == "nis"
    assert reparsed["sharpness"] == 12


def test_gamescope_sharpness_inversion_and_removal():
    assert parse_gamescope_params("--fsr-sharpness 0")["sharpness"] == 20
    assert parse_gamescope_params("--sharpness 20")["sharpness"] == 0
    assert parse_gamescope_params("--sharpness=5")["sharpness"] == 15

    res = update_gamescope_params("-F fsr --sharpness 10", {"sharpness": 20})
    assert "--sharpness 0" in res
    removed = update_gamescope_params("-F fsr --sharpness 10", {"sharpness": -1})
    assert "--sharpness" not in removed
    assert "-F fsr" in removed


def test_value_starting_with_dash_not_treated_as_option():
    raw = "--filter -f -W 1280"
    parsed = parse_gamescope_params(raw)
    assert parsed["valid"] is True
    assert parsed["filter"] == "-f"
    assert parsed["fullscreen"] is False
    assert parsed["outputWidth"] == 1280


def test_duplicates_invalid_numbers_and_missing_values():
    raw = "-W bad -W 1280 -S fit --scaler integer -H"
    parsed = parse_gamescope_params(raw)
    assert parsed["valid"] is True
    assert parsed["outputWidth"] == 1280
    assert parsed["outputHeight"] == 0
    assert parsed["scaler"] == "integer"

    updated = update_gamescope_params(raw, {"outputWidth": 1920, "scaler": "fill"})
    assert updated.count("-W") == 1
    assert "-W 1920" in updated
    assert "-S" not in updated
    assert "--scaler fill" in updated
    assert updated.endswith("-H")


def test_unclosed_quote_preserves_raw_string():
    bad = "-W 1920 --cursor '/unclosed path"
    parsed = parse_gamescope_params(bad)
    assert parsed["valid"] is False
    assert parsed["preset"] == PRESET_CUSTOM
    assert update_gamescope_params(bad, {"fullscreen": True}) == bad

    tokens, ok = split_params_safe(bad)
    assert ok is False
    assert tokens == bad.split()


def test_upscaler_parse_update_and_presets():
    assert build_preset_params(TOOL_UPSCALER, PRESET_SHARP_FULLSCREEN) == "-m fast -U lanczos"
    assert build_preset_params(TOOL_UPSCALER, PRESET_PIXEL) is None

    parsed = parse_upscaler_params("--upsampler=lanczos --model fast")
    assert parsed["valid"] is True
    assert parsed["preset"] == PRESET_SHARP_FULLSCREEN
    assert parsed["model"] == "fast"
    assert parsed["upsampler"] == "lanczos"

    raw = "--profile 'My Profile' -m fast --crop-top 19"
    updated = update_upscaler_params(raw, {"cropBottom": 10, "model": "8x32", "cropTop": 0})
    assert "--profile 'My Profile'" in updated
    assert "-m 8x32" in updated
    assert "--crop-top" not in updated
    assert "--crop-bottom 10" in updated
    assert parse_upscaler_params(updated)["preset"] == PRESET_CUSTOM


def test_gamescope_presets_require_valid_resolution():
    assert build_preset_params(TOOL_GAMESCOPE, PRESET_SHARP_FULLSCREEN, None) is None
    assert build_preset_params(TOOL_GAMESCOPE, PRESET_SHARP_FULLSCREEN, (0, 1080)) is None
    assert build_preset_params(TOOL_GAMESCOPE, PRESET_SHARP_FULLSCREEN, (1920, 1080)) == "-W 1920 -H 1080 -f -F fsr"
    assert build_preset_params(TOOL_GAMESCOPE, PRESET_PIXEL, (2560, 1440)) == "-W 2560 -H 1440 -f -F pixel"

    assert parse_gamescope_params("-W 1920 -H 1080 -f -F fsr")["preset"] == PRESET_SHARP_FULLSCREEN
    assert parse_gamescope_params("--fullscreen --filter=fsr --output-width 1280 --output-height 720")["preset"] == PRESET_SHARP_FULLSCREEN
    assert parse_gamescope_params("-W 1920 -H 1080 -f -F pixel")["preset"] == PRESET_PIXEL
    assert parse_gamescope_params("-W 1920 -H 1080 -f -F fsr --sharpness 5")["preset"] == PRESET_CUSTOM
    assert parse_gamescope_params("")["preset"] == PRESET_CUSTOM


def test_launcher_apply_gamescope_shlex_fallback_and_mutual_exclusion(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gamescope" if name == "gamescope" else None)
    monkeypatch.setattr("core.launchers.launcher_base_game.SystemUtils.get_upscaler_path", staticmethod(lambda *a, **kw: "/usr/bin/upscale"))

    card = GameCard(
        name="Test",
        path="/tmp/game.exe",
        prefix="default",
        vndb="",
        gamescope=GameScope(enabled="true", parameters="--cursor '/tmp/my cursor.png' -f"),
        rtUpscaler=RtUpscaler(enabled="true", parameters="-m fast"),
    )
    launcher = LauncherWineGame("Test", card_override=card)
    assert launcher.resolve_display_tool() == TOOL_GAMESCOPE
    cmd = launcher.apply_gamescope(["wine", "game.exe"])
    assert cmd[:4] == ["gamescope", "--cursor", "/tmp/my cursor.png", "-f"]

    # 坏引号退回空格切分不崩
    card.gamescope.parameters = "--cursor '/unclosed -f"
    cmd_bad = launcher.apply_gamescope(["wine", "game.exe"])
    assert cmd_bad[:4] == ["gamescope", "--cursor", "'/unclosed", "-f"]

    # 末尾多余的分隔符不重复拼接，中间的保留
    for params in ("-f --", "-f -- --"):
        card.gamescope.parameters = params
        cmd_sep = launcher.apply_gamescope(["wine", "game.exe"])
        assert cmd_sep[:3] == ["gamescope", "-f", "--"]
        assert cmd_sep.count("--") == 1 + launcher.wrap_gamescope_child(["wine", "game.exe"]).count("--")
    card.gamescope.parameters = "-f -- mangohud"
    assert launcher.apply_gamescope(["wine", "game.exe"])[:5] == ["gamescope", "-f", "--", "mangohud", "--"]

    # Gamescope 未安装时自动退回 upscaler
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert launcher.resolve_display_tool() == TOOL_UPSCALER
    assert launcher.apply_gamescope(["wine", "game.exe"]) == ["wine", "game.exe"]

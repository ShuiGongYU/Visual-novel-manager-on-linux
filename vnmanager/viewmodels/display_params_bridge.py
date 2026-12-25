"""向 QML 暴露的画面增强参数解析与预设生成桥接对象。"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QObject, Slot

from core.display_params import (
    PRESET_CUSTOM,
    TOOL_GAMESCOPE,
    TOOL_UPSCALER,
    build_preset_params,
    parse_gamescope_params,
    parse_upscaler_params,
    update_gamescope_params,
    update_upscaler_params,
)
from core.system_utils import SystemUtils


class DisplayParamsBridge(QObject):
    """两页共用的无状态参数桥接器，避免在 QML 里解析命令行参数。"""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)

    @Slot(str, str, result="QVariantMap")
    def parseParams(self, tool: str, params: str) -> dict[str, Any]:
        if tool == TOOL_GAMESCOPE:
            return parse_gamescope_params(params)
        if tool == TOOL_UPSCALER:
            return parse_upscaler_params(params)
        return {"valid": True, "preset": PRESET_CUSTOM}

    @Slot(str, str, "QVariantMap", result=str)
    def updateParams(self, tool: str, params: str, changes: dict[str, Any]) -> str:
        payload = dict(changes or {})
        if tool == TOOL_GAMESCOPE:
            return update_gamescope_params(params, payload)
        if tool == TOOL_UPSCALER:
            return update_upscaler_params(params, payload)
        return params or ""

    @Slot(str, str, result=str)
    def presetParams(self, tool: str, preset: str) -> str:
        # 分辨率探测可能启动子进程，只在用户选 Gamescope 预设时调用
        resolution = None
        if tool == TOOL_GAMESCOPE:
            resolution = SystemUtils.get_mainscreen_resolution()
        result = build_preset_params(tool, preset, resolution=resolution)
        return result or ""

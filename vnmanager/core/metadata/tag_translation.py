from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Optional

from core import config

logger = logging.getLogger(__name__)

_TRANSLATION_PATH = config.BASE_DIR / "assets" / "vndb-tags-translation.json"
_lock = threading.Lock()
_translations: Optional[dict[str, str]] = None


def is_chinese_language(language: str) -> bool:
    """判断界面语言代码是否为中文。"""
    code = str(language or "").strip().lower().replace("_", "-")
    return code == "zh" or code.startswith("zh-")


def _load_translations(path: Path = _TRANSLATION_PATH) -> dict[str, str]:
    global _translations
    if _translations is not None:
        return _translations
    with _lock:
        if _translations is not None:
            return _translations
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                _translations = {
                    str(k): str(v)
                    for k, v in raw.items()
                    if isinstance(k, str) and isinstance(v, str) and v.strip()
                }
            else:
                _translations = {}
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("[TagTranslation] 加载翻译表失败 (%s): %s", path, exc)
            _translations = {}
        return _translations


def reset_translation_cache() -> None:
    """清空翻译缓存（主要供测试使用）。"""
    global _translations
    with _lock:
        _translations = None


def translate_tag(name: str, language: str = "") -> str:
    """仅中文界面翻译标签；未命中或非中文时返回原文。"""
    raw = str(name or "")
    if not raw or not is_chinese_language(language):
        return raw
    table = _load_translations()
    return table.get(raw, raw)

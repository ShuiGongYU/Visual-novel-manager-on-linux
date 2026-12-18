from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# 常见括号噪声（方括号、六角括号、圆括号及其全角形式）
_BRACKET_PATTERNS = (
    re.compile(r"\[[^\[\]]*\]"),
    re.compile(r"【[^【】]*】"),
    re.compile(r"［[^［］]*］"),
    re.compile(r"\([^()]*\)"),
    re.compile(r"（[^（）]*）"),
)

# 独立版本号噪声（如 Ver.1.2、ver 1.02、v1.02），避免误伤标题末尾单个数字（如 Steins;Gate 0）
_VERSION_PATTERNS = (
    re.compile(r"(?i)(?:^|\s)ver\.?\s*\d+(?:\.\d+)*[a-z]?(?=\s|$)"),
    re.compile(r"(?i)(?:^|\s)v\d+(?:\.\d+)+[a-z]?(?=\s|$)"),
)


class NameExtractor:
    """从目录名或原始标题中清洗出规范游戏名。"""

    @staticmethod
    def extract(raw_name: str, regex_pattern: str = "", remove_brackets: bool = True) -> str:
        if not raw_name or not isinstance(raw_name, str):
            return ""

        original = raw_name.strip()
        if not original:
            return ""

        working = original
        regex_matched = ""

        if regex_pattern:
            try:
                match = re.search(regex_pattern, working)
                if match:
                    if match.groups():
                        group_val = next((g for g in match.groups() if g is not None), match.group(0))
                        regex_matched = group_val.strip()
                    else:
                        regex_matched = match.group(0).strip()
                    if regex_matched:
                        working = regex_matched
            except re.error as e:
                logger.warning(f"自定义名称提取正则无效 '{regex_pattern}': {e}")

        if remove_brackets:
            for _ in range(2):
                for pattern in _BRACKET_PATTERNS:
                    working = pattern.sub(" ", working)

        for pattern in _VERSION_PATTERNS:
            working = pattern.sub(" ", working)

        working = re.sub(r"\s+", " ", working).strip()
        working = working.strip(" \t\r\n-_")
        working = re.sub(r"\s+", " ", working).strip()

        if working:
            return working
        if regex_matched:
            return regex_matched
        return original

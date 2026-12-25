from __future__ import annotations

from collections import deque
import re
from typing import Iterable, Iterator, Optional

MAX_DISPLAY_LINES = 5000

LEVEL_ALL = "all"
LEVEL_WARNING = "warning"
LEVEL_ERROR = "error"
VALID_LEVELS = (LEVEL_ALL, LEVEL_WARNING, LEVEL_ERROR)

LINE_LEVEL_NORMAL = 0
LINE_LEVEL_WARNING = 1
LINE_LEVEL_ERROR = 2

# 统一替换会被 QTextDocument 视作换行的字符
_LINE_BREAK_RE = re.compile(r"[\r\n\v\f\x85\u2028\u2029]+")

# 常见行首时间前缀，如 "2026-12-25 16:15:33 - " 或 "16:15:33 "
_LEADING_TS_RE = re.compile(
    r"^\s*(?:\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:\s*[-|]\s*|\s+)|\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s+)"
)

# Wine/DXVK 日志前缀（兼容带进程号的 0020:0024:err: 形式）
_WINE_LEVEL_RE = re.compile(r"(?:^|[\s\[:])(fixme|warn|err):")

# 绝大多数行不含任何级别标记，先用它快速排除
_LEVEL_HINT_RE = re.compile(r"fixme:|warn:|err:|ERROR|CRITICAL|WARN|Traceback|Error:|Exception:")

# 避开路径分隔符与标识符字符，防止把路径中的片段误判为日志级别
_ERROR_WORD_RE = re.compile(r"(?<![A-Za-z0-9_/\\.\-])(?:ERROR|CRITICAL)(?![A-Za-z0-9_/\\.\-])")
_WARN_WORD_RE = re.compile(r"(?<![A-Za-z0-9_/\\.\-])(?:WARNING|WARN)(?![A-Za-z0-9_/\\.\-])")
_TRACEBACK_RE = re.compile(r"^\s*Traceback(?:\s*\(most recent call last\))?:")
_EXCEPTION_RE = re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception):")


def normalize_level_filter(level: str) -> str:
    value = str(level or "").strip().lower()
    return value if value in VALID_LEVELS else LEVEL_ALL


def sanitize_log_line(line: str) -> str:
    """将行内残留的特殊换行符替换为空格，确保与 QTextDocument 行号一致。"""
    if not line:
        return ""
    if _LINE_BREAK_RE.search(line) is None:
        return line
    return _LINE_BREAK_RE.sub(" ", line)


def utf16_len(text: str) -> int:
    """返回字符串按 UTF-16 代码单元计算的长度（与 Qt 文档偏移一致）。"""
    if text.isascii():
        return len(text)
    return len(text.encode("utf-16-le")) // 2


def char_to_utf16(text: str, index: int) -> int:
    """将 Python 码点索引换算为 UTF-16 代码单元偏移。"""
    if index <= 0:
        return 0
    if text.isascii():
        return min(index, len(text))
    return len(text[:index].encode("utf-16-le")) // 2


def classify_line_level(line: str) -> int:
    """将单行日志分级为普通(0)、警告(1)或错误(2)。"""
    if _LEVEL_HINT_RE.search(line) is None:
        return LINE_LEVEL_NORMAL

    wine_match = _WINE_LEVEL_RE.search(line)
    if wine_match is not None:
        tag = wine_match.group(1)
        if tag == "fixme":
            return LINE_LEVEL_NORMAL
        if tag == "err":
            return LINE_LEVEL_ERROR
        return LINE_LEVEL_WARNING

    body = _LEADING_TS_RE.sub("", line, count=1)
    if (
        _ERROR_WORD_RE.search(line)
        or _TRACEBACK_RE.search(body)
        or _EXCEPTION_RE.search(body)
    ):
        return LINE_LEVEL_ERROR
    if _WARN_WORD_RE.search(line):
        return LINE_LEVEL_WARNING
    return LINE_LEVEL_NORMAL


def matches_level(line_level: int, filter_level: str) -> bool:
    if filter_level == LEVEL_ERROR:
        return line_level >= LINE_LEVEL_ERROR
    if filter_level == LEVEL_WARNING:
        return line_level >= LINE_LEVEL_WARNING
    return True


def filter_lines(lines: Iterable[str], filter_level: str) -> Iterator[str]:
    """逐行清洗并按级别过滤。"""
    for raw in lines:
        line = sanitize_log_line(raw)
        if filter_level == LEVEL_ALL or matches_level(classify_line_level(line), filter_level):
            yield line


def filter_lines_capped(
    lines: Iterable[str],
    filter_level: str,
    limit: int = MAX_DISPLAY_LINES,
) -> tuple[list[str], bool]:
    """清洗并按级别过滤，仅保留最后 limit 行，返回 (保留行, 是否超限截断)。"""
    cap = max(1, int(limit))
    kept: deque[str] = deque(maxlen=cap)
    matched = 0
    for line in filter_lines(lines, filter_level):
        kept.append(line)
        matched += 1
    return list(kept), matched > cap


def find_text_matches(lines: list[str], query: str) -> list[tuple[int, int, int]]:
    """不区分大小写纯文本匹配，返回 (行号, 行内 UTF-16 起, UTF-16 长度)。"""
    if not query:
        return []
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    matches: list[tuple[int, int, int]] = []
    for row, line in enumerate(lines):
        if line.isascii():
            for m in pattern.finditer(line):
                matches.append((row, m.start(), m.end() - m.start()))
        else:
            for m in pattern.finditer(line):
                start_u16 = char_to_utf16(line, m.start())
                end_u16 = char_to_utf16(line, m.end())
                matches.append((row, start_u16, end_u16 - start_u16))
    return matches


def compute_line_offsets_utf16(lines: list[str]) -> list[int]:
    """计算每行在拼接后文档中的 UTF-16 起始偏移。"""
    offsets: list[int] = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += utf16_len(line) + 1
    return offsets


def compute_trim_utf16_chars(lines: list[str]) -> int:
    """计算从文档开头删除 lines 时对应的 UTF-16 字符数（含每行分隔符）。"""
    return sum(utf16_len(line) + 1 for line in lines)


def find_new_lines(known: list[str], latest: list[str]) -> Optional[list[str]]:
    """返回 latest 接在 known 之后的新增行，两者没有重叠时返回 None。"""
    if not known:
        return latest
    # 内存日志满额后会丢弃最旧的行，不能只比较开头
    for start in range(max(0, len(known) - len(latest)), len(known)):
        overlap = len(known) - start
        if known[start] == latest[0] and known[start:] == latest[:overlap]:
            return latest[overlap:]
    return None

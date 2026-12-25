from __future__ import annotations

import re
from typing import Optional

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from viewmodels.game_log_filter import (
    LINE_LEVEL_ERROR,
    LINE_LEVEL_WARNING,
    char_to_utf16,
    classify_line_level,
    utf16_len,
)


class GameLogHighlighter(QSyntaxHighlighter):
    """日志语法高亮：区分错误/警告行颜色，并高亮搜索匹配与当前命中项。"""

    def __init__(self, document: Optional[QTextDocument] = None) -> None:
        super().__init__(document)
        self._error_fg = QColor("#FF453A")
        self._warning_fg = QColor("#FF9F0A")
        self._match_bg = QColor(255, 214, 10, 88)
        self._current_match_bg = QColor(255, 159, 10, 220)
        self._current_match_fg = QColor("#111111")

        self._error_fmt = QTextCharFormat()
        self._warning_fmt = QTextCharFormat()
        self._match_fmt = QTextCharFormat()
        self._current_match_fmt = QTextCharFormat()
        self._rebuild_formats()

        self._query = ""
        self._pattern: Optional[re.Pattern[str]] = None
        self._current_block = -1
        self._current_start = -1
        self._current_length = 0

    def _rebuild_formats(self) -> None:
        self._error_fmt = QTextCharFormat()
        self._error_fmt.setForeground(self._error_fg)

        self._warning_fmt = QTextCharFormat()
        self._warning_fmt.setForeground(self._warning_fg)

        self._match_fmt = QTextCharFormat()
        self._match_fmt.setBackground(self._match_bg)

        self._current_match_fmt = QTextCharFormat()
        self._current_match_fmt.setBackground(self._current_match_bg)
        self._current_match_fmt.setForeground(self._current_match_fg)

    def set_colors(
        self,
        error_fg: str,
        warning_fg: str,
        match_bg: str,
        current_match_bg: str,
        current_match_fg: str,
    ) -> None:
        next_error = QColor(error_fg)
        next_warning = QColor(warning_fg)
        next_match_bg = QColor(match_bg)
        next_current_bg = QColor(current_match_bg)
        next_current_fg = QColor(current_match_fg)
        if (
            next_error == self._error_fg
            and next_warning == self._warning_fg
            and next_match_bg == self._match_bg
            and next_current_bg == self._current_match_bg
            and next_current_fg == self._current_match_fg
        ):
            return
        self._error_fg = next_error
        self._warning_fg = next_warning
        self._match_bg = next_match_bg
        self._current_match_bg = next_current_bg
        self._current_match_fg = next_current_fg
        self._rebuild_formats()
        if self.document() is not None:
            self.rehighlight()

    def set_search(self, query: str) -> None:
        if query == self._query:
            return
        self._query = query
        self._pattern = re.compile(re.escape(query), re.IGNORECASE) if query else None
        self._current_block = -1
        self._current_start = -1
        self._current_length = 0
        if self.document() is not None:
            self.rehighlight()

    def set_current_match(self, block_number: int, start: int, length: int) -> None:
        old_block_no = self._current_block
        if (
            block_number == self._current_block
            and start == self._current_start
            and length == self._current_length
        ):
            return
        self._current_block = block_number
        self._current_start = start
        self._current_length = length
        doc = self.document()
        if doc is None:
            return
        for number in {old_block_no, block_number}:
            if number >= 0:
                block = doc.findBlockByNumber(number)
                if block.isValid():
                    self.rehighlightBlock(block)

    def highlightBlock(self, text: str) -> None:
        level = classify_line_level(text)
        total_len = utf16_len(text)
        base_fmt: Optional[QTextCharFormat] = None
        if level == LINE_LEVEL_ERROR:
            self.setFormat(0, total_len, self._error_fmt)
            base_fmt = self._error_fmt
        elif level == LINE_LEVEL_WARNING:
            self.setFormat(0, total_len, self._warning_fmt)
            base_fmt = self._warning_fmt

        if self._pattern is None or not text:
            return

        block_no = self.currentBlock().blockNumber()
        is_ascii = text.isascii()
        for match in self._pattern.finditer(text):
            if is_ascii:
                start = match.start()
                length = match.end() - start
            else:
                start = char_to_utf16(text, match.start())
                length = char_to_utf16(text, match.end()) - start
            if (
                block_no == self._current_block
                and start == self._current_start
                and length == self._current_length
            ):
                self.setFormat(start, length, self._current_match_fmt)
            else:
                fmt = QTextCharFormat(base_fmt) if base_fmt is not None else QTextCharFormat()
                fmt.merge(self._match_fmt)
                self.setFormat(start, length, fmt)

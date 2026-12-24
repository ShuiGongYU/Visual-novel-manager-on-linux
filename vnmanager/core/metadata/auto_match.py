from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Iterable, Optional

from core.metadata.matching import max_title_similarity, normalize_title

AUTO_MATCH_THRESHOLD = 0.92
AUTO_MATCH_MARGIN = 0.05
_FLOAT_EPS = 1e-9


class TitleSearchError(StrEnum):
    """轻量标题查询的错误分类。"""

    NONE = "none"
    EMPTY = "empty"
    RATE_LIMITED = "rate_limited"
    NETWORK = "network"


@dataclass(frozen=True)
class TitleSearchResult:
    """轻量标题查询结果（供 VNDB / Bangumi 通用）。"""

    results: list[dict[str, Any]]
    error: TitleSearchError = TitleSearchError.NONE
    message: str = ""


@dataclass(frozen=True)
class MatchResult:
    """高置信度自动匹配结果。"""

    vndb_id: Optional[str]
    score: float
    reason: str

    @property
    def matched_id(self) -> Optional[str]:
        return self.vndb_id


def _extract_candidate_titles(entry: dict[str, Any]) -> list[str]:
    """提取 VNDB / Bangumi 条目中的主标题、原名、中文名与全部别名。"""
    titles: list[str] = []
    for key in ("title", "alttitle", "name", "name_cn"):
        val = str(entry.get(key) or "").strip()
        if val:
            titles.append(val)

    raw_titles = entry.get("titles") or []
    if isinstance(raw_titles, list):
        for item in raw_titles:
            if not isinstance(item, dict):
                continue
            for sub_key in ("title", "latin"):
                sub_val = str(item.get(sub_key) or "").strip()
                if sub_val:
                    titles.append(sub_val)
    return titles


def pick_confident_match(
    clean_name: str,
    results: Iterable[dict[str, Any]],
    *,
    threshold: float = AUTO_MATCH_THRESHOLD,
    margin: float = AUTO_MATCH_MARGIN,
) -> MatchResult:
    """从轻量标题查询结果中选出唯一高置信度匹配。

    规则：最高相似度需达到 threshold（默认 0.92），且存在第二名时需领先至少 margin（默认 0.05）；
    唯一的完全同名条目不受 margin 限制，避免被续作或合集拖累。
    """
    query = str(clean_name or "").strip()
    if not normalize_title(query):
        return MatchResult(vndb_id=None, score=0.0, reason="empty_query")

    scored_by_id: dict[str, float] = {}
    for entry in results or ():
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("id")
        vid = str(raw_id).strip() if raw_id is not None else ""
        if not vid:
            continue
        cand_titles = _extract_candidate_titles(entry)
        score = max_title_similarity([query], cand_titles) if cand_titles else 0.0
        prev = scored_by_id.get(vid)
        if prev is None or score > prev:
            scored_by_id[vid] = score

    if not scored_by_id:
        return MatchResult(vndb_id=None, score=0.0, reason="no_results")

    ranked = sorted(scored_by_id.items(), key=lambda item: item[1], reverse=True)
    best_id, best_score = ranked[0]

    if best_score + _FLOAT_EPS < threshold:
        return MatchResult(vndb_id=None, score=best_score, reason="below_threshold")

    if len(ranked) >= 2:
        second_score = ranked[1][1]
        unique_exact = best_score >= 1.0 and second_score < 1.0
        if not unique_exact and (best_score - second_score) + _FLOAT_EPS < margin:
            return MatchResult(vndb_id=None, score=best_score, reason="ambiguous_margin")

    return MatchResult(vndb_id=best_id, score=best_score, reason="matched")

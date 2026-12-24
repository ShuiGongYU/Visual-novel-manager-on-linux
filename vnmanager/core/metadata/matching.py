import re
import unicodedata
from difflib import SequenceMatcher
from typing import Iterable

from core.metadata.models import MetadataRecord

# 与 PotatoVN 对齐：标题相似度低于 0.7（编辑距离超过 30%）视为不同游戏
SAME_GAME_SIMILARITY_THRESHOLD = 0.7

# 仅统一分隔符，保留 ! * + 等可区分作品的符号
_SEPARATOR_RE = re.compile(r"[\s_~〜:\-‐‑–—−]+")


def normalize_title(text: str) -> str:
    folded = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return _SEPARATOR_RE.sub(" ", folded).strip()


def title_similarity(a: str, b: str) -> float:
    na = normalize_title(a)
    nb = normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def max_title_similarity(candidates_a: Iterable[str], candidates_b: Iterable[str]) -> float:
    list_a = [c for c in candidates_a if normalize_title(c)]
    list_b = [c for c in candidates_b if normalize_title(c)]
    if not list_a or not list_b:
        return 0.0
    best = 0.0
    for ca in list_a:
        for cb in list_b:
            score = title_similarity(ca, cb)
            if score > best:
                best = score
                if best >= 1.0:
                    return 1.0
    return best


def are_same_game(
    a: MetadataRecord,
    b: MetadataRecord,
    threshold: float = SAME_GAME_SIMILARITY_THRESHOLD,
) -> bool:
    return max_title_similarity(a.candidate_titles(), b.candidate_titles()) >= threshold

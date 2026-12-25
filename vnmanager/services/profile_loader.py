from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Signal

from core.game_manager import GameManager
from core.library_insights import GameFacts, LibraryInsights, compute_library_insights
from core.metadata.detail import DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.user_overrides import (
    resolve_effective_length_minutes,
    resolve_effective_tags,
)
from core.model.game_card import GameCard
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


def _public_rating(detail: GameDetail) -> float:
    ratings = detail.ratings if isinstance(detail.ratings, dict) else {}
    for key in ("vndb", "bangumi"):
        raw = ratings.get(key)
        try:
            val = float(raw) if raw is not None and not isinstance(raw, bool) else 0.0
        except (TypeError, ValueError):
            val = 0.0
        if val > 0.0:
            return val
    return 0.0


def _collect_voice_actors(detail: GameDetail) -> tuple[str, ...]:
    names: list[str] = []
    for ch in detail.characters:
        for va in ch.voice_actors:
            clean = (va or "").strip()
            if clean:
                names.append(clean)
    return tuple(names)


def _facts_from_card(card: GameCard, detail: GameDetail) -> GameFacts:
    tags = tuple(
        t for t in resolve_effective_tags(card, detail)
        if isinstance(t, DetailTag) and t.name
    )
    return GameFacts(
        name=card.name,
        status=card.status,
        my_rating=int(card.my_rating or 0),
        public_rating=_public_rating(detail),
        # 与资料库会社筛选取同一字段，保证数量和点开后的列表一致
        developers=tuple(card.developers),
        voice_actors=_collect_voice_actors(detail),
        tags=tags,
        length_minutes=resolve_effective_length_minutes(card, detail),
    )


class ProfileLoadWorker(ManagedThread):
    """后台读取全部游戏卡与详情缓存，产出 LibraryInsights。"""

    insightsReady = Signal(object, object)  # (LibraryInsights, updated_cache)

    def __init__(
        self,
        detail_store: Optional[DetailStore] = None,
        detail_cache: Optional[dict[str, tuple[int, GameDetail]]] = None,
    ) -> None:
        super().__init__()
        self._store = detail_store or DetailStore()
        self._cache: dict[str, tuple[int, GameDetail]] = dict(detail_cache or {})

    def _load_detail_cached(self, detail_id: str) -> GameDetail:
        if not detail_id or not self._store.is_valid_id(detail_id):
            return GameDetail()
        path = self._store.base_dir / f"{detail_id}.json"
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            self._cache.pop(detail_id, None)
            return GameDetail()

        cached = self._cache.get(detail_id)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]

        try:
            detail = self._store.load(detail_id)
        except Exception as exc:
            logger.warning("[ProfileLoadWorker] 读取详情 %s 失败: %s", detail_id, exc)
            detail = GameDetail()
        self._cache[detail_id] = (mtime_ns, detail)
        return detail

    def run(self) -> None:
        games = GameManager.list_games()
        active_ids: set[str] = set()
        facts_list: list[GameFacts] = []

        for card in games.values():
            if self.isInterruptionRequested():
                return
            did = (card.detail_id or "").strip()
            if did:
                active_ids.add(did)
                detail = self._load_detail_cached(did)
            else:
                detail = GameDetail()
            try:
                facts_list.append(_facts_from_card(card, detail))
            except (AttributeError, TypeError, ValueError) as exc:
                logger.warning("[ProfileLoadWorker] 游戏 %s 的资料异常，已忽略: %s", card.name, exc)
                facts_list.append(_facts_from_card(card, GameDetail()))

        # 回收已删除游戏的详情缓存
        pruned_cache = {k: v for k, v in self._cache.items() if k in active_ids}
        insights = compute_library_insights(facts_list)
        if not self.isInterruptionRequested():
            self.insightsReady.emit(insights, pruned_cache)

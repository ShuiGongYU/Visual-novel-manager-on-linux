from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from core.accounts.bangumi_client import BangumiAccountClient, normalize_bangumi_id
from core.accounts.collection_sync import (
    PLATFORM_BANGUMI,
    PLATFORM_VNDB,
    RemoteCollectionState,
    remote_state_from_bangumi,
    remote_state_from_vndb,
)
from core.accounts.errors import AccountError, AccountErrorKind
from core.accounts.vndb_client import VndbAccountClient, normalize_vndb_id
from core.model.game_card import GameCard
from core.model.game_notes import sync_notes_and_comment
from services.accounts.accounts_service import AccountsService


def _normalize_remote_id(platform: str, raw_id: str) -> str:
    clean = str(raw_id or "").strip()
    if not clean:
        return ""
    if platform == PLATFORM_VNDB:
        if clean.lower().startswith("sgdb"):
            return ""
        return normalize_vndb_id(clean)
    if platform == PLATFORM_BANGUMI:
        return normalize_bangumi_id(clean)
    return ""


def card_pull_snapshot(card: GameCard) -> tuple[Any, ...]:
    """生成本地记录快照，确认写入前检测是否被中途修改。"""
    return (
        str(card.status or ""),
        int(card.my_rating or 0),
        str(card.comment or ""),
        str(card.public_note_id or ""),
        bool(card.private_comment),
        str(card.vndb or ""),
        str(card.bangumi or ""),
    )


@dataclass(frozen=True)
class RecordPullFieldDiff:
    field: str
    local_value: Any
    remote_value: Any
    is_overwrite: bool


@dataclass(frozen=True)
class RecordPullDiff:
    game_name: str
    platform: str
    remote_id: str
    local_snapshot: tuple[Any, ...]
    fill_fields: tuple[RecordPullFieldDiff, ...]
    overwrite_fields: tuple[RecordPullFieldDiff, ...]
    remote_private: Optional[bool] = None

    @property
    def has_fill(self) -> bool:
        return bool(self.fill_fields)

    @property
    def has_overwrite(self) -> bool:
        return bool(self.overwrite_fields)


@dataclass(frozen=True)
class RecordPullPlan:
    diffs: tuple[RecordPullDiff, ...]
    uncollected_count: int = 0
    skipped_busy_count: int = 0

    @property
    def overwrite_diffs(self) -> tuple[RecordPullDiff, ...]:
        return tuple(d for d in self.diffs if d.has_overwrite)


class RecordPullService:
    """独立拉取 VNDB / Bangumi 线上个人记录并按覆盖规则生成差异。"""

    def __init__(
        self,
        accounts_service: Optional[AccountsService] = None,
        *,
        vndb_client_factory: Callable[[str], VndbAccountClient] = VndbAccountClient,
        bangumi_client_factory: Callable[[str], BangumiAccountClient] = BangumiAccountClient,
    ) -> None:
        self._accounts = accounts_service if accounts_service is not None else AccountsService(
            vndb_client_factory=vndb_client_factory,
            bangumi_client_factory=bangumi_client_factory,
        )
        self._vndb_client_factory = vndb_client_factory
        self._bangumi_client_factory = bangumi_client_factory

    def fetch_platform_records(self, platform: str) -> dict[str, RemoteCollectionState]:
        """后台线程调用：分页读取该平台全部线上记录，不读写 GameManager。"""
        plat = str(platform or "").strip().lower()
        if plat == PLATFORM_VNDB:
            state = self._accounts.vndb_state()
            if not state.logged_in:
                raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "VNDB account is not signed in.")
            entries = self._vndb_client_factory(state.token).list_ulist_entries(user_id=state.user_id)
            return {vid: remote_state_from_vndb(entry) for vid, entry in entries.items()}
        if plat == PLATFORM_BANGUMI:
            token = self._accounts.ensure_bangumi_token()
            collections = self._bangumi_client_factory(token).list_collections(subject_type=4)
            return {sid: remote_state_from_bangumi(col) for sid, col in collections.items()}
        raise ValueError(f"Unsupported platform: {platform}")

    @staticmethod
    def _diff_card_against_remote(
        card: GameCard,
        platform: str,
        remote_id: str,
        remote: RemoteCollectionState,
    ) -> Optional[RecordPullDiff]:
        fill: list[RecordPullFieldDiff] = []
        overwrite: list[RecordPullFieldDiff] = []

        # 线上「想玩」映射为 not_started，按规则不改变本地状态
        if remote.status and remote.status != "not_started" and remote.status != card.status:
            item = RecordPullFieldDiff(
                field="status",
                local_value=str(card.status or "not_started"),
                remote_value=remote.status,
                is_overwrite=(str(card.status or "not_started") != "not_started"),
            )
            (overwrite if item.is_overwrite else fill).append(item)

        if remote.rating > 0 and remote.rating != int(card.my_rating or 0):
            local_rating = int(card.my_rating or 0)
            item = RecordPullFieldDiff(
                field="rating",
                local_value=local_rating,
                remote_value=remote.rating,
                is_overwrite=(local_rating > 0),
            )
            (overwrite if item.is_overwrite else fill).append(item)

        remote_private: Optional[bool] = None
        if remote.comment:
            has_uploaded_comment = bool(card.public_note_id) and bool(card.comment)
            if remote.comment != card.comment:
                item = RecordPullFieldDiff(
                    field="comment",
                    local_value=str(card.comment or ""),
                    remote_value=remote.comment,
                    is_overwrite=has_uploaded_comment,
                )
                (overwrite if item.is_overwrite else fill).append(item)
            if platform == PLATFORM_BANGUMI and bool(remote.private_comment) != bool(card.private_comment):
                remote_private = bool(remote.private_comment)

        if not fill and not overwrite and remote_private is None:
            return None

        return RecordPullDiff(
            game_name=card.name,
            platform=platform,
            remote_id=remote_id,
            local_snapshot=card_pull_snapshot(card),
            fill_fields=tuple(fill),
            overwrite_fields=tuple(overwrite),
            remote_private=remote_private,
        )

    def build_plan_single(
        self,
        games: dict[str, GameCard],
        platform: str,
        remote_map: dict[str, RemoteCollectionState],
        *,
        target_names: Optional[Iterable[str]] = None,
        is_game_busy: Optional[Callable[[str], bool]] = None,
    ) -> RecordPullPlan:
        """主线程调用：按单平台生成更新计划。"""
        selected_names = list(target_names) if target_names is not None else list(games.keys())
        diffs: list[RecordPullDiff] = []
        uncollected = 0
        skipped_busy = 0

        for name in selected_names:
            card = games.get(name)
            if card is None:
                continue
            rid = _normalize_remote_id(platform, getattr(card, platform, ""))
            if not rid:
                continue
            if is_game_busy is not None and is_game_busy(name):
                skipped_busy += 1
                continue
            remote = remote_map.get(rid)
            if remote is None or not remote.exists:
                uncollected += 1
                continue
            diff = self._diff_card_against_remote(card, platform, rid, remote)
            if diff is not None:
                diffs.append(diff)

        return RecordPullPlan(diffs=tuple(diffs), uncollected_count=uncollected, skipped_busy_count=skipped_busy)

    def build_plan_imported(
        self,
        games: dict[str, GameCard],
        target_names: Iterable[str],
        remote_by_platform: dict[str, dict[str, RemoteCollectionState]],
        *,
        is_game_busy: Optional[Callable[[str], bool]] = None,
    ) -> RecordPullPlan:
        """导入自动匹配后专用：每部游戏只取一个来源，Bangumi 已收藏则用 Bangumi，否则用 VNDB。"""
        bgm_map = remote_by_platform.get(PLATFORM_BANGUMI)
        vndb_map = remote_by_platform.get(PLATFORM_VNDB)
        diffs: list[RecordPullDiff] = []
        uncollected = 0
        skipped_busy = 0

        for name in target_names:
            card = games.get(name)
            if card is None:
                continue
            bgm_id = _normalize_remote_id(PLATFORM_BANGUMI, card.bangumi)
            vndb_id = _normalize_remote_id(PLATFORM_VNDB, card.vndb)
            if not bgm_id and not vndb_id:
                continue
            if is_game_busy is not None and is_game_busy(name):
                skipped_busy += 1
                continue

            chosen_platform = ""
            chosen_id = ""
            chosen_remote: Optional[RemoteCollectionState] = None

            if bgm_map is not None and bgm_id:
                remote_bgm = bgm_map.get(bgm_id)
                if remote_bgm is not None and remote_bgm.exists:
                    chosen_platform = PLATFORM_BANGUMI
                    chosen_id = bgm_id
                    chosen_remote = remote_bgm

            if chosen_remote is None and vndb_map is not None and vndb_id:
                remote_vndb = vndb_map.get(vndb_id)
                if remote_vndb is not None and remote_vndb.exists:
                    chosen_platform = PLATFORM_VNDB
                    chosen_id = vndb_id
                    chosen_remote = remote_vndb

            if chosen_remote is None:
                if (bgm_map is not None and bgm_id) or (vndb_map is not None and vndb_id):
                    uncollected += 1
                continue

            diff = self._diff_card_against_remote(card, chosen_platform, chosen_id, chosen_remote)
            if diff is not None:
                diffs.append(diff)

        return RecordPullPlan(diffs=tuple(diffs), uncollected_count=uncollected, skipped_busy_count=skipped_busy)

    @staticmethod
    def build_apply_updates(card: GameCard, diff: RecordPullDiff, *, overwrite: bool) -> Optional[dict[str, Any]]:
        """生成写回 GameManager.update_game 的字典；本地快照已变化时返回 None。"""
        if card_pull_snapshot(card) != diff.local_snapshot:
            return None

        fields = list(diff.fill_fields)
        if overwrite:
            fields.extend(diff.overwrite_fields)

        updates: dict[str, Any] = {}
        comment_to_apply: Optional[str] = None
        for item in fields:
            if item.field == "status":
                updates["status"] = item.remote_value
            elif item.field == "rating":
                updates["my_rating"] = max(0, min(10, int(item.remote_value or 0)))
            elif item.field == "comment":
                comment_to_apply = str(item.remote_value)

        if comment_to_apply is not None:
            next_notes, next_public_id, next_comment = sync_notes_and_comment(
                card.notes,
                card.public_note_id,
                comment_to_apply,
                legacy_key=card.name,
                prefer_comment=True,
                preserve_previous=True,
            )
            updates["notes"] = next_notes
            updates["public_note_id"] = next_public_id
            updates["comment"] = next_comment

        if diff.platform == PLATFORM_BANGUMI and diff.remote_private is not None:
            # 仅在写入短评或本身无需覆盖时同步私密标记
            if comment_to_apply is not None or overwrite or not diff.has_overwrite:
                updates["private_comment"] = bool(diff.remote_private)

        return updates

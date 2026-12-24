from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable, Optional

from core.accounts.bangumi_client import BangumiCollection
from core.accounts.vndb_client import VNDB_MUTUAL_STATUS_LABEL_IDS, VndbListEntry

PLATFORM_VNDB = "vndb"
PLATFORM_BANGUMI = "bangumi"
SUPPORTED_PLATFORMS = (PLATFORM_VNDB, PLATFORM_BANGUMI)

DIRECTION_UPLOAD = "upload"
DIRECTION_DOWNLOAD = "download"

# 本地状态到远端状态码映射（not_started 不上传状态）
VNDB_STATUS_TO_LABEL: dict[str, int] = {
    "playing": 1,
    "completed": 2,
    "on_hold": 3,
}
VNDB_MUTUAL_LABEL_TO_STATUS: dict[int, tuple[str, str]] = {
    1: ("playing", ""),
    2: ("completed", ""),
    3: ("on_hold", ""),
    4: ("on_hold", "mapped_dropped_to_on_hold"),
}
VNDB_WISHLIST_LABEL_ID = 5

BANGUMI_STATUS_TO_TYPE: dict[str, int] = {
    "playing": 3,
    "completed": 2,
    "on_hold": 4,
}
BANGUMI_TYPE_TO_STATUS: dict[int, tuple[str, str]] = {
    1: ("not_started", "mapped_wishlist_to_not_started"),
    2: ("completed", ""),
    3: ("playing", ""),
    4: ("on_hold", ""),
    5: ("on_hold", "mapped_dropped_to_on_hold"),
}


def vndb_vote_to_rating(vote: int) -> int:
    """将 VNDB 10-100 评分按四舍五入映射为 1-10，0 保持 0。"""
    raw = int(vote or 0)
    if raw <= 0:
        return 0
    rounded = int((Decimal(raw) / Decimal(10)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return max(1, min(10, rounded))


@dataclass(frozen=True)
class RemoteCollectionState:
    platform: str
    exists: bool
    status: str = ""
    raw_status_code: int = 0
    status_hint_key: str = ""
    rating: int = 0
    comment: str = ""
    private_comment: bool = False
    raw_label_ids: tuple[int, ...] = ()

    def fingerprint(self) -> tuple[Any, ...]:
        """生成线上状态快照，用于在确认写入前检测线上是否中途发生变化。"""
        return (
            self.platform,
            self.exists,
            self.raw_status_code,
            self.rating,
            self.comment,
            self.private_comment if self.platform == PLATFORM_BANGUMI else False,
            self.raw_label_ids,
        )


@dataclass(frozen=True)
class LocalCollectionState:
    status: str
    rating: int
    comment: str
    private_comment: bool

    def fingerprint(self) -> tuple[Any, ...]:
        """生成本地状态快照，用于确认前检测本地卡片或字段是否已发生变化。"""
        return (
            str(self.status or ""),
            int(self.rating or 0),
            str(self.comment or ""),
            bool(self.private_comment),
        )


@dataclass(frozen=True)
class SyncFieldDiff:
    field: str
    local_value: Any
    remote_value: Any
    changed: bool
    selectable: bool = False
    selected: bool = False
    hint_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "localValue": self.local_value,
            "remoteValue": self.remote_value,
            "changed": self.changed,
            "selectable": self.selectable,
            "selected": self.selected,
            "hintKey": self.hint_key,
        }


@dataclass(frozen=True)
class SyncPreview:
    platform: str
    direction: str
    game_name: str
    remote_id: str
    remote_exists: bool
    diffs: tuple[SyncFieldDiff, ...]
    remote_snapshot: tuple[Any, ...]
    local_snapshot: tuple[Any, ...] = ()
    blocked_hint_key: str = ""

    @property
    def has_changes(self) -> bool:
        return any(item.changed for item in self.diffs)

    @property
    def selected_fields(self) -> frozenset[str]:
        return frozenset(item.field for item in self.diffs if item.selectable and item.selected)

    @property
    def has_selected_changes(self) -> bool:
        if self.blocked_hint_key:
            return False
        selected = self.selected_fields
        # Bangumi 新建收藏必须带收藏类型
        if (
            self.platform == PLATFORM_BANGUMI
            and self.direction == DIRECTION_UPLOAD
            and not self.remote_exists
        ):
            return "status" in selected
        return bool(selected)

    def with_field_selected(self, field: str, selected: bool) -> "SyncPreview":
        updated = []
        for item in self.diffs:
            if item.field == field and item.selectable:
                updated.append(replace(item, selected=bool(selected)))
            else:
                updated.append(item)
        return replace(self, diffs=tuple(updated))


def remote_state_from_vndb(entry: VndbListEntry) -> RemoteCollectionState:
    if not entry.exists:
        return RemoteCollectionState(platform=PLATFORM_VNDB, exists=False)
    status_code = 0
    mapped_status = ""
    hint_key = ""
    # 优先读取互斥状态标签 1-4，均不存在时才回退 Wishlist(5)
    for lid in entry.label_ids:
        if lid in VNDB_MUTUAL_LABEL_TO_STATUS:
            status_code = lid
            mapped_status, hint_key = VNDB_MUTUAL_LABEL_TO_STATUS[lid]
            break
    if not mapped_status and VNDB_WISHLIST_LABEL_ID in entry.label_ids:
        status_code = VNDB_WISHLIST_LABEL_ID
        mapped_status = "not_started"
        hint_key = "mapped_wishlist_to_not_started"
    return RemoteCollectionState(
        platform=PLATFORM_VNDB,
        exists=True,
        status=mapped_status,
        raw_status_code=status_code,
        status_hint_key=hint_key,
        rating=vndb_vote_to_rating(entry.vote),
        comment=entry.notes,
        private_comment=False,
        raw_label_ids=entry.label_ids,
    )


def remote_state_from_bangumi(collection: BangumiCollection) -> RemoteCollectionState:
    if not collection.exists:
        return RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=False)
    mapped_status, hint_key = BANGUMI_TYPE_TO_STATUS.get(collection.collection_type, ("", ""))
    return RemoteCollectionState(
        platform=PLATFORM_BANGUMI,
        exists=True,
        status=mapped_status,
        raw_status_code=collection.collection_type,
        status_hint_key=hint_key,
        rating=max(0, min(10, int(collection.rate or 0))),
        comment=collection.comment,
        private_comment=bool(collection.private),
    )


def _diff_item(
    field: str,
    local_value: Any,
    remote_value: Any,
    changed: bool,
    *,
    default_selected: Optional[bool] = None,
    hint_key: str = "",
) -> SyncFieldDiff:
    selectable = bool(changed)
    if not selectable:
        selected = False
    elif default_selected is None:
        selected = True
    else:
        selected = bool(default_selected)
    return SyncFieldDiff(
        field=field,
        local_value=local_value,
        remote_value=remote_value,
        changed=bool(changed),
        selectable=selectable,
        selected=selected,
        hint_key=hint_key,
    )


def build_sync_preview(
    *,
    platform: str,
    direction: str,
    game_name: str,
    remote_id: str,
    local: LocalCollectionState,
    remote: RemoteCollectionState,
) -> SyncPreview:
    """对比本地与远端状态，生成逐字段可选择的差异清单。"""
    diffs: list[SyncFieldDiff] = []
    blocked_hint_key = ""

    if direction == DIRECTION_UPLOAD:
        target_status_code = (
            VNDB_STATUS_TO_LABEL.get(local.status)
            if platform == PLATFORM_VNDB
            else BANGUMI_STATUS_TO_TYPE.get(local.status)
        )
        # Bangumi 未收藏且本地为未开始时没有可用的收藏类型，禁止 POST
        if platform == PLATFORM_BANGUMI and not remote.exists and target_status_code is None:
            blocked_hint_key = "bangumi_new_collection_requires_status"
            diffs.append(
                SyncFieldDiff("status", local.status, remote.status, False, False, False, blocked_hint_key)
            )
            diffs.append(
                SyncFieldDiff("rating", local.rating, remote.rating, False, False, False, blocked_hint_key)
            )
            diffs.append(
                SyncFieldDiff("comment", local.comment, remote.comment, False, False, False, blocked_hint_key)
            )
            diffs.append(
                SyncFieldDiff(
                    "private_comment",
                    local.private_comment,
                    remote.private_comment,
                    False,
                    False,
                    False,
                    blocked_hint_key,
                )
            )
            return SyncPreview(
                platform=platform,
                direction=direction,
                game_name=game_name,
                remote_id=remote_id,
                remote_exists=remote.exists,
                diffs=tuple(diffs),
                remote_snapshot=remote.fingerprint(),
                local_snapshot=local.fingerprint(),
                blocked_hint_key=blocked_hint_key,
            )

        if target_status_code is None:
            diffs.append(
                _diff_item("status", local.status, remote.status, False, hint_key="skip_not_started_status")
            )
        else:
            status_changed = (
                remote.raw_status_code != target_status_code
                or (
                    platform == PLATFORM_VNDB
                    and not any(lid == target_status_code for lid in remote.raw_label_ids if lid in VNDB_MUTUAL_STATUS_LABEL_IDS)
                )
            )
            diffs.append(_diff_item("status", local.status, remote.status, status_changed))

        if local.rating <= 0:
            diffs.append(_diff_item("rating", 0, remote.rating, False, hint_key="skip_unrated"))
        else:
            diffs.append(_diff_item("rating", local.rating, remote.rating, remote.rating != local.rating))

        comment_changed = remote.comment != local.comment
        clear_comment = comment_changed and not local.comment and bool(remote.comment)
        diffs.append(
            _diff_item(
                "comment",
                local.comment,
                remote.comment,
                comment_changed,
                default_selected=not clear_comment,
                hint_key="skip_clear_comment" if clear_comment else "",
            )
        )

        if platform == PLATFORM_BANGUMI:
            priv_changed = remote.private_comment != local.private_comment
            make_public = priv_changed and remote.private_comment and not local.private_comment
            diffs.append(
                _diff_item(
                    "private_comment",
                    local.private_comment,
                    remote.private_comment,
                    priv_changed,
                    default_selected=not make_public,
                    hint_key="skip_make_public" if make_public else "",
                )
            )
    else:
        if not remote.exists:
            diffs.append(SyncFieldDiff("status", local.status, "", False, False, False, "remote_not_collected"))
            diffs.append(SyncFieldDiff("rating", local.rating, 0, False, False, False, "remote_not_collected"))
            diffs.append(SyncFieldDiff("comment", local.comment, "", False, False, False, "remote_not_collected"))
            if platform == PLATFORM_BANGUMI:
                diffs.append(
                    SyncFieldDiff(
                        "private_comment", local.private_comment, False, False, False, False, "remote_not_collected"
                    )
                )
        else:
            status_changed = bool(remote.status) and remote.status != local.status
            diffs.append(
                _diff_item(
                    "status",
                    local.status,
                    remote.status,
                    status_changed,
                    hint_key=remote.status_hint_key,
                )
            )
            rating_changed = remote.rating != local.rating
            clear_rating = rating_changed and remote.rating <= 0 and local.rating > 0
            diffs.append(
                _diff_item(
                    "rating",
                    local.rating,
                    remote.rating,
                    rating_changed,
                    default_selected=not clear_rating,
                    hint_key="skip_clear_rating" if clear_rating else "",
                )
            )
            comment_changed = remote.comment != local.comment
            clear_comment = comment_changed and not remote.comment and bool(local.comment)
            diffs.append(
                _diff_item(
                    "comment",
                    local.comment,
                    remote.comment,
                    comment_changed,
                    default_selected=not clear_comment,
                    hint_key="skip_clear_comment" if clear_comment else "",
                )
            )
            if platform == PLATFORM_BANGUMI:
                priv_changed = remote.private_comment != local.private_comment
                make_public = priv_changed and local.private_comment and not remote.private_comment
                diffs.append(
                    _diff_item(
                        "private_comment",
                        local.private_comment,
                        remote.private_comment,
                        priv_changed,
                        default_selected=not make_public,
                        hint_key="skip_make_public" if make_public else "",
                    )
                )

    return SyncPreview(
        platform=platform,
        direction=direction,
        game_name=game_name,
        remote_id=remote_id,
        remote_exists=remote.exists,
        diffs=tuple(diffs),
        remote_snapshot=remote.fingerprint(),
        local_snapshot=local.fingerprint(),
        blocked_hint_key=blocked_hint_key,
    )


def build_local_updates_from_remote(
    remote: RemoteCollectionState,
    selected_fields: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """根据远端状态及用户选中的字段构造写回 GameCard 的更新字典。"""
    if not remote.exists:
        return {}
    chosen = set(selected_fields) if selected_fields is not None else {"status", "rating", "comment", "private_comment"}
    updates: dict[str, Any] = {}
    if "status" in chosen and remote.status:
        updates["status"] = remote.status
    if "rating" in chosen:
        updates["my_rating"] = max(0, min(10, int(remote.rating or 0)))
    if "comment" in chosen:
        updates["comment"] = remote.comment
    if remote.platform == PLATFORM_BANGUMI and "private_comment" in chosen:
        updates["private_comment"] = bool(remote.private_comment)
    return updates


def build_vndb_upload_kwargs(
    local: LocalCollectionState,
    remote: RemoteCollectionState,
    selected_fields: Iterable[str],
) -> dict[str, Any]:
    """构造 VNDB PATCH 参数，仅包含被选中且合法的字段。"""
    chosen = set(selected_fields)
    kwargs: dict[str, Any] = {}
    if "status" in chosen and local.status in VNDB_STATUS_TO_LABEL:
        kwargs["existing_label_ids"] = remote.raw_label_ids
        kwargs["status_label_id"] = VNDB_STATUS_TO_LABEL[local.status]
    if "rating" in chosen and local.rating > 0:
        kwargs["vote"] = int(local.rating) * 10
    if "comment" in chosen:
        kwargs["notes"] = local.comment
    return kwargs


def build_bangumi_upload_kwargs(
    local: LocalCollectionState,
    remote: RemoteCollectionState,
    selected_fields: Iterable[str],
) -> dict[str, Any]:
    """构造 Bangumi 收藏写入参数，未选中的字段绝不出现在请求体中。"""
    chosen = set(selected_fields)
    kwargs: dict[str, Any] = {}
    if "status" in chosen and local.status in BANGUMI_STATUS_TO_TYPE:
        kwargs["collection_type"] = BANGUMI_STATUS_TO_TYPE[local.status]
    if "rating" in chosen and local.rating > 0:
        kwargs["rate"] = int(local.rating)
    if "comment" in chosen:
        kwargs["comment"] = local.comment
    if "private_comment" in chosen:
        kwargs["private"] = bool(local.private_comment)
    return kwargs

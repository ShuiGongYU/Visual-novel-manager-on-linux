from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from core.accounts.bangumi_client import BangumiAccountClient
from core.accounts.collection_sync import (
    DIRECTION_DOWNLOAD,
    DIRECTION_UPLOAD,
    PLATFORM_BANGUMI,
    PLATFORM_VNDB,
    LocalCollectionState,
    RemoteCollectionState,
    SyncPreview,
    build_bangumi_upload_kwargs,
    build_local_updates_from_remote,
    build_sync_preview,
    build_vndb_upload_kwargs,
    remote_state_from_bangumi,
    remote_state_from_vndb,
)
from core.accounts.errors import AccountError, AccountErrorKind
from core.accounts.vndb_client import VndbAccountClient
from core.game_manager import GameManager
from services.accounts.accounts_service import AccountsService


@dataclass(frozen=True)
class SyncConfirmResult:
    applied: bool
    remote_changed: bool = False
    local_changed: bool = False
    new_preview: Optional[SyncPreview] = None
    local_updates: Optional[dict[str, Any]] = None
    latest_remote: Optional[RemoteCollectionState] = None


class CollectionSyncService:
    """手动触发的收藏同步服务：先预览差异，确认时校验本地与线上均未变化再按选中字段写入。"""

    def __init__(
        self,
        accounts_service: Optional[AccountsService] = None,
        *,
        game_manager: Any = GameManager,
        vndb_client_factory: Callable[[str], VndbAccountClient] = VndbAccountClient,
        bangumi_client_factory: Callable[[str], BangumiAccountClient] = BangumiAccountClient,
    ) -> None:
        self._accounts = accounts_service if accounts_service is not None else AccountsService(
            vndb_client_factory=vndb_client_factory,
            bangumi_client_factory=bangumi_client_factory,
        )
        self._game_manager = game_manager
        self._vndb_client_factory = vndb_client_factory
        self._bangumi_client_factory = bangumi_client_factory

    def _local_and_remote_id(self, game_name: str, platform: str) -> tuple[LocalCollectionState, str]:
        card = self._game_manager.get_game(game_name)
        if card is None:
            raise AccountError(AccountErrorKind.UNKNOWN, f"Game '{game_name}' not found.")
        remote_id = card.vndb if platform == PLATFORM_VNDB else card.bangumi
        remote_id = str(remote_id or "").strip()
        if not remote_id:
            raise AccountError(AccountErrorKind.NO_ID, f"Game has no {platform} ID.")
        local = LocalCollectionState(
            status=card.status,
            rating=int(card.my_rating or 0),
            comment=str(card.comment or ""),
            private_comment=bool(card.private_comment),
        )
        return local, remote_id

    def _fetch_remote(self, platform: str, remote_id: str) -> RemoteCollectionState:
        if platform == PLATFORM_VNDB:
            state = self._accounts.vndb_state()
            if not state.logged_in:
                raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "VNDB account is not signed in.")
            client = self._vndb_client_factory(state.token)
            entry = client.get_ulist_entry(remote_id, user_id=state.user_id)
            return remote_state_from_vndb(entry)
        if platform == PLATFORM_BANGUMI:
            token = self._accounts.ensure_bangumi_token()
            client = self._bangumi_client_factory(token)
            collection = client.get_collection(remote_id)
            return remote_state_from_bangumi(collection)
        raise AccountError(AccountErrorKind.UNKNOWN, f"Unsupported platform: {platform}")

    def preview(self, game_name: str, platform: str, direction: str) -> SyncPreview:
        if direction not in (DIRECTION_UPLOAD, DIRECTION_DOWNLOAD):
            raise ValueError(f"Unsupported sync direction: {direction}")
        local, remote_id = self._local_and_remote_id(game_name, platform)
        remote = self._fetch_remote(platform, remote_id)
        return build_sync_preview(
            platform=platform,
            direction=direction,
            game_name=game_name,
            remote_id=remote_id,
            local=local,
            remote=remote,
        )

    def confirm(self, preview: SyncPreview) -> SyncConfirmResult:
        if not preview.has_selected_changes:
            return SyncConfirmResult(applied=False)

        local, remote_id = self._local_and_remote_id(preview.game_name, preview.platform)
        latest_remote = self._fetch_remote(preview.platform, remote_id)

        local_changed = (
            remote_id != preview.remote_id
            or (bool(preview.local_snapshot) and local.fingerprint() != preview.local_snapshot)
        )
        remote_changed = latest_remote.fingerprint() != preview.remote_snapshot
        if local_changed or remote_changed:
            refreshed = build_sync_preview(
                platform=preview.platform,
                direction=preview.direction,
                game_name=preview.game_name,
                remote_id=remote_id,
                local=local,
                remote=latest_remote,
            )
            return SyncConfirmResult(
                applied=False,
                remote_changed=remote_changed,
                local_changed=local_changed,
                new_preview=refreshed,
            )

        selected = preview.selected_fields
        if preview.direction == DIRECTION_UPLOAD:
            if preview.platform == PLATFORM_VNDB:
                state = self._accounts.vndb_state()
                if not state.logged_in:
                    raise AccountError(AccountErrorKind.NOT_LOGGED_IN, "VNDB account is not signed in.")
                kwargs = build_vndb_upload_kwargs(local, latest_remote, selected)
                if not kwargs:
                    return SyncConfirmResult(applied=False)
                self._vndb_client_factory(state.token).patch_ulist_entry(remote_id, **kwargs)
            elif preview.platform == PLATFORM_BANGUMI:
                if not latest_remote.exists and local.status == "not_started":
                    return SyncConfirmResult(applied=False)
                token = self._accounts.ensure_bangumi_token()
                kwargs = build_bangumi_upload_kwargs(local, latest_remote, selected)
                if not kwargs:
                    return SyncConfirmResult(applied=False)
                self._bangumi_client_factory(token).upsert_collection(remote_id, **kwargs)
            else:
                raise AccountError(AccountErrorKind.UNKNOWN, f"Unsupported platform: {preview.platform}")
            return SyncConfirmResult(applied=True)

        if not latest_remote.exists:
            return SyncConfirmResult(applied=False)

        updates = build_local_updates_from_remote(latest_remote, selected)
        return SyncConfirmResult(applied=False, local_updates=updates, latest_remote=latest_remote)

    def apply_local_updates(self, preview: SyncPreview, result: SyncConfirmResult) -> SyncConfirmResult:
        """在主线程写回拉取结果，避免与其他游戏记录写入互相覆盖；写入前再次核对本地数据。"""
        if not result.local_updates or result.latest_remote is None:
            return result
        local, remote_id = self._local_and_remote_id(preview.game_name, preview.platform)
        if remote_id != preview.remote_id or local.fingerprint() != preview.local_snapshot:
            refreshed = build_sync_preview(
                platform=preview.platform,
                direction=preview.direction,
                game_name=preview.game_name,
                remote_id=remote_id,
                local=local,
                remote=result.latest_remote,
            )
            return SyncConfirmResult(applied=False, local_changed=True, new_preview=refreshed)
        self._game_manager.update_game(preview.game_name, result.local_updates)
        return SyncConfirmResult(applied=True)

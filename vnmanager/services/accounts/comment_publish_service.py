from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from core.accounts.bangumi_client import BangumiAccountClient, normalize_bangumi_id
from core.accounts.collection_sync import BANGUMI_STATUS_TO_TYPE
from core.accounts.errors import AccountError, AccountErrorKind
from services.accounts.accounts_service import AccountsService

ACTION_PUBLISH = "publish"
ACTION_CLEAR = "clear"
ACTION_STATE_SYNC = "state_sync"

OUTCOME_PUBLISHED = "published"
OUTCOME_UNCHANGED = "unchanged"
OUTCOME_CLEARED = "cleared"
OUTCOME_CLEAR_SKIPPED = "clear_skipped"
OUTCOME_NEEDS_STATUS = "needs_status"
OUTCOME_NEEDS_OVERWRITE = "needs_overwrite"
OUTCOME_STATE_SYNCED = "state_synced"
OUTCOME_STATE_SKIPPED_NO_STATUS = "state_skipped_no_status"


@dataclass(frozen=True)
class CommentPublishRequest:
    """主线程生成的不可变短评/状态评分同步快照；worker 严禁反向读写 GameManager。"""

    request_id: int
    game_name: str
    bangumi_id: str
    action: str
    comment: str = ""
    previous_comment: str = ""
    local_status: str = ""
    private_comment: bool = False
    chosen_status: str = ""
    overwrite_confirmed: bool = False
    expected_remote_comment: Optional[str] = None
    status_value: Optional[str] = None
    rating_value: Optional[int] = None
    local_rating: int = 0


@dataclass(frozen=True)
class CommentPublishResult:
    request: CommentPublishRequest
    outcome: str
    remote_comment: str = ""
    remote_exists: bool = False
    applied_status: str = ""


class CommentPublishService:
    """单条 Bangumi 短评自动上传与清空服务。"""

    def __init__(
        self,
        accounts_service: Optional[AccountsService] = None,
        *,
        bangumi_client_factory: Callable[[str], BangumiAccountClient] = BangumiAccountClient,
    ) -> None:
        self._accounts = accounts_service if accounts_service is not None else AccountsService(
            bangumi_client_factory=bangumi_client_factory,
        )
        self._bangumi_client_factory = bangumi_client_factory

    def execute(self, request: CommentPublishRequest) -> CommentPublishResult:
        if request.action not in (ACTION_PUBLISH, ACTION_CLEAR, ACTION_STATE_SYNC):
            raise ValueError(f"Unsupported comment publish action: {request.action}")

        subject_id = normalize_bangumi_id(request.bangumi_id)
        if not subject_id:
            raise AccountError(AccountErrorKind.NO_ID, "Missing Bangumi subject ID.")

        if request.action == ACTION_STATE_SYNC:
            return self._execute_state_sync(subject_id, request)

        token = self._accounts.ensure_bangumi_token()
        client: Any = self._bangumi_client_factory(token)
        collection = client.get_collection(subject_id)

        # 本地为私密时必须随写请求带 private=true；本地为公开时不传该字段，避免覆盖线上私密设置
        private_arg: Optional[bool] = True if request.private_comment else None

        if request.action == ACTION_CLEAR:
            if not collection.exists or collection.comment != request.previous_comment:
                return CommentPublishResult(
                    request=request,
                    outcome=OUTCOME_CLEAR_SKIPPED,
                    remote_comment=collection.comment,
                    remote_exists=collection.exists,
                )
            client.upsert_collection(
                subject_id,
                comment="",
                private=private_arg,
            )
            return CommentPublishResult(
                request=request,
                outcome=OUTCOME_CLEARED,
                remote_comment="",
                remote_exists=True,
            )

        if collection.exists:
            needs_private = request.private_comment and not collection.private
            if collection.comment == request.comment and not needs_private:
                return CommentPublishResult(
                    request=request,
                    outcome=OUTCOME_UNCHANGED,
                    remote_comment=collection.comment,
                    remote_exists=True,
                )
            differs = bool(collection.comment) and collection.comment != request.comment
            matches_previous = bool(request.previous_comment) and collection.comment == request.previous_comment
            matches_expected = (
                request.overwrite_confirmed
                and request.expected_remote_comment is not None
                and collection.comment == request.expected_remote_comment
            )
            if differs and not matches_previous and not matches_expected:
                return CommentPublishResult(
                    request=request,
                    outcome=OUTCOME_NEEDS_OVERWRITE,
                    remote_comment=collection.comment,
                    remote_exists=True,
                )
            client.upsert_collection(
                subject_id,
                comment=request.comment,
                private=private_arg,
            )
            return CommentPublishResult(
                request=request,
                outcome=OUTCOME_PUBLISHED,
                remote_comment=request.comment,
                remote_exists=True,
            )

        target_status = ""
        if request.chosen_status in BANGUMI_STATUS_TO_TYPE:
            target_status = request.chosen_status
        elif request.local_status in BANGUMI_STATUS_TO_TYPE:
            target_status = request.local_status
        else:
            return CommentPublishResult(
                request=request,
                outcome=OUTCOME_NEEDS_STATUS,
                remote_comment="",
                remote_exists=False,
            )

        client.upsert_collection(
            subject_id,
            collection_type=BANGUMI_STATUS_TO_TYPE[target_status],
            comment=request.comment,
            private=private_arg,
        )
        applied_status = target_status if target_status != request.local_status else ""
        return CommentPublishResult(
            request=request,
            outcome=OUTCOME_PUBLISHED,
            remote_comment=request.comment,
            remote_exists=False,
            applied_status=applied_status,
        )

    def _execute_state_sync(
        self,
        subject_id: str,
        request: CommentPublishRequest,
    ) -> CommentPublishResult:
        send_type = (
            BANGUMI_STATUS_TO_TYPE.get(request.status_value)
            if request.status_value is not None
            else None
        )
        send_rate = (
            int(request.rating_value)
            if (request.rating_value is not None and int(request.rating_value) > 0)
            else None
        )
        if send_type is None and send_rate is None:
            return CommentPublishResult(request=request, outcome=OUTCOME_UNCHANGED)

        token = self._accounts.ensure_bangumi_token()
        client: Any = self._bangumi_client_factory(token)
        collection = client.get_collection(subject_id)

        if collection.exists:
            kwargs: dict[str, Any] = {}
            if send_type is not None and collection.collection_type != send_type:
                kwargs["collection_type"] = send_type
            if send_rate is not None and collection.rate != send_rate:
                kwargs["rate"] = send_rate
            if not kwargs:
                return CommentPublishResult(
                    request=request,
                    outcome=OUTCOME_UNCHANGED,
                    remote_comment=collection.comment,
                    remote_exists=True,
                )
            # 已收藏时只提交有变化的字段，绝不碰 private 或 comment
            client.upsert_collection(subject_id, **kwargs)
            return CommentPublishResult(
                request=request,
                outcome=OUTCOME_STATE_SYNCED,
                remote_comment=collection.comment,
                remote_exists=True,
            )

        target_type = (
            send_type
            if send_type is not None
            else BANGUMI_STATUS_TO_TYPE.get(request.local_status)
        )
        if target_type is None:
            return CommentPublishResult(
                request=request,
                outcome=OUTCOME_STATE_SKIPPED_NO_STATUS,
                remote_exists=False,
            )

        kwargs = {"collection_type": target_type}
        new_rate = send_rate if send_rate is not None else (
            int(request.local_rating) if int(request.local_rating or 0) > 0 else None
        )
        if new_rate is not None:
            kwargs["rate"] = new_rate
        if request.private_comment:
            kwargs["private"] = True
        client.upsert_collection(subject_id, **kwargs)
        return CommentPublishResult(
            request=request,
            outcome=OUTCOME_STATE_SYNCED,
            remote_exists=False,
        )

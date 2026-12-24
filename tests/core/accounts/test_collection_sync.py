from __future__ import annotations

from core.accounts.bangumi_client import BangumiCollection
from core.accounts.collection_sync import (
    DIRECTION_DOWNLOAD,
    DIRECTION_UPLOAD,
    PLATFORM_BANGUMI,
    PLATFORM_VNDB,
    LocalCollectionState,
    build_bangumi_upload_kwargs,
    build_sync_preview,
    build_vndb_upload_kwargs,
    remote_state_from_bangumi,
    remote_state_from_vndb,
    vndb_vote_to_rating,
)
from core.accounts.vndb_client import VndbListEntry


def test_vndb_vote_half_up_rounding():
    assert vndb_vote_to_rating(0) == 0
    assert vndb_vote_to_rating(85) == 9
    assert vndb_vote_to_rating(75) == 8
    assert vndb_vote_to_rating(1) == 1
    assert vndb_vote_to_rating(94) == 9


def test_vndb_mapping_and_upload_omits_not_started_and_zero_rating():
    remote = remote_state_from_vndb(VndbListEntry(exists=True, vote=85, label_ids=(4, 5, 6, 9), notes="old"))
    assert remote.status == "on_hold"
    assert remote.status_hint_key == "mapped_dropped_to_on_hold"
    assert remote.rating == 9

    local = LocalCollectionState(status="not_started", rating=0, comment="new", private_comment=True)
    preview = build_sync_preview(
        platform=PLATFORM_VNDB,
        direction=DIRECTION_UPLOAD,
        game_name="Test",
        remote_id="v1",
        local=local,
        remote=remote,
    )
    by_field = {d.field: d for d in preview.diffs}
    assert by_field["status"].changed is False
    assert by_field["status"].selectable is False
    assert by_field["status"].hint_key == "skip_not_started_status"
    assert by_field["rating"].changed is False
    assert by_field["rating"].hint_key == "skip_unrated"
    assert by_field["comment"].changed is True
    assert by_field["comment"].selected is True
    assert "private_comment" not in by_field

    kwargs = build_vndb_upload_kwargs(local, remote, preview.selected_fields)
    assert kwargs == {"notes": "new"}


def test_default_unselected_for_destructive_overwrites():
    # 上传：本地空短评、不私密 -> 线上非空短评、私密，均默认不选中
    remote = remote_state_from_bangumi(
        BangumiCollection(exists=True, collection_type=3, rate=8, comment="keep remote", private=True)
    )
    local = LocalCollectionState(status="playing", rating=8, comment="", private_comment=False)
    up_preview = build_sync_preview(
        platform=PLATFORM_BANGUMI,
        direction=DIRECTION_UPLOAD,
        game_name="Test",
        remote_id="297264",
        local=local,
        remote=remote,
    )
    up_fields = {d.field: d for d in up_preview.diffs}
    assert up_fields["comment"].changed is True
    assert up_fields["comment"].selected is False
    assert up_fields["comment"].hint_key == "skip_clear_comment"
    assert up_fields["private_comment"].changed is True
    assert up_fields["private_comment"].selected is False
    assert up_fields["private_comment"].hint_key == "skip_make_public"
    assert up_preview.has_selected_changes is False

    # 拉取：线上未评分、空短评、公开 -> 本地有评分、短评、私密，均默认不选中
    remote_empty = remote_state_from_bangumi(
        BangumiCollection(exists=True, collection_type=2, rate=0, comment="", private=False)
    )
    local_rich = LocalCollectionState(status="playing", rating=9, comment="local note", private_comment=True)
    down_preview = build_sync_preview(
        platform=PLATFORM_BANGUMI,
        direction=DIRECTION_DOWNLOAD,
        game_name="Test",
        remote_id="297264",
        local=local_rich,
        remote=remote_empty,
    )
    down_fields = {d.field: d for d in down_preview.diffs}
    assert down_fields["status"].selected is True
    assert down_fields["rating"].selected is False
    assert down_fields["rating"].hint_key == "skip_clear_rating"
    assert down_fields["comment"].selected is False
    assert down_fields["comment"].hint_key == "skip_clear_comment"
    assert down_fields["private_comment"].selected is False
    assert down_fields["private_comment"].hint_key == "skip_make_public"


def test_bangumi_new_collection_blocks_not_started():
    remote = remote_state_from_bangumi(BangumiCollection(exists=False))
    local = LocalCollectionState(status="not_started", rating=8, comment="hi", private_comment=True)
    preview = build_sync_preview(
        platform=PLATFORM_BANGUMI,
        direction=DIRECTION_UPLOAD,
        game_name="Test",
        remote_id="297264",
        local=local,
        remote=remote,
    )
    assert preview.blocked_hint_key == "bangumi_new_collection_requires_status"
    assert preview.has_selected_changes is False
    assert all(not d.selectable and not d.selected for d in preview.diffs)


def test_bangumi_new_collection_requires_status_selected():
    preview = build_sync_preview(
        platform=PLATFORM_BANGUMI,
        direction=DIRECTION_UPLOAD,
        game_name="Test",
        remote_id="297264",
        local=LocalCollectionState(status="playing", rating=8, comment="", private_comment=False),
        remote=remote_state_from_bangumi(BangumiCollection(exists=False)),
    )
    assert preview.has_selected_changes is True
    assert preview.with_field_selected("status", False).has_selected_changes is False


def test_vndb_wishlist_only_when_no_mutual_status():
    remote_both = remote_state_from_vndb(VndbListEntry(exists=True, vote=76, label_ids=(2, 5, 6), notes=""))
    assert remote_both.status == "completed"
    assert remote_both.raw_status_code == 2

    remote_wish = remote_state_from_vndb(VndbListEntry(exists=True, vote=0, label_ids=(5, 6), notes=""))
    assert remote_wish.status == "not_started"
    assert remote_wish.status_hint_key == "mapped_wishlist_to_not_started"


def test_bangumi_upload_kwargs_only_include_selected():
    remote = remote_state_from_bangumi(
        BangumiCollection(exists=True, collection_type=3, rate=6, comment="old", private=True)
    )
    local = LocalCollectionState(status="completed", rating=9, comment="new", private_comment=False)
    kwargs = build_bangumi_upload_kwargs(local, remote, {"status", "rating"})
    assert kwargs == {"collection_type": 2, "rate": 9}

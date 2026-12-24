from __future__ import annotations

from core import config
from core.accounts.collection_sync import (
    DIRECTION_UPLOAD,
    PLATFORM_BANGUMI,
    LocalCollectionState,
    RemoteCollectionState,
    build_bangumi_upload_kwargs,
    build_sync_preview,
)
from core.game_manager import GameManager
from core.model.game_card import GameCard
from core.model.game_notes import (
    add_note,
    delete_note,
    legacy_note_id,
    set_note_public,
    sync_notes_and_comment,
    update_note,
)
from viewmodels.game_detail_vm import GameDetailViewModel


def test_legacy_comment_migrates_with_stable_id():
    c1 = GameCard.from_dict("ATRI", {"path": "/a.exe", "prefix": "p", "vndb": "v1", "comment": "神作"})
    c2 = GameCard.from_dict("ATRI", {"path": "/a.exe", "prefix": "p", "vndb": "v1", "comment": "神作"})
    assert len(c1.notes) == 1
    assert c1.public_note_id == legacy_note_id("ATRI")
    assert c1.public_note_id == c2.public_note_id
    assert c1.comment == "神作"


def test_single_public_note_uniqueness_and_crud():
    notes, pub_id, comment = sync_notes_and_comment([], "", "")
    assert (notes, pub_id, comment) == ([], "", "")

    # 空白文本被拒绝
    ok, notes, pub_id, comment = add_note(notes, pub_id, "   ", True)
    assert ok is False

    ok, notes, pub_id, comment = add_note(notes, pub_id, "第一条", True)
    assert ok is True
    first_id = pub_id
    assert comment == "第一条"

    ok, notes, pub_id, comment = add_note(notes, pub_id, "私密笔记", False)
    assert ok is True
    second_id = [n["id"] for n in notes if n["id"] != first_id][0]
    assert pub_id == first_id
    assert comment == "第一条"

    # 切换公开条目后原条目自动转为仅本地，comment 同步切换
    ok, notes, pub_id, comment = set_note_public(notes, pub_id, second_id, True)
    assert ok is True
    assert pub_id == second_id
    assert comment == "私密笔记"

    ok, notes, pub_id, comment = update_note(notes, pub_id, second_id, "已修改")
    assert ok is True
    assert comment == "已修改"

    # 取消公开清空 comment 但保留条目
    ok, notes, pub_id, comment = set_note_public(notes, pub_id, second_id, False)
    assert ok is True
    assert pub_id == ""
    assert comment == ""
    assert len(notes) == 2

    # 删除公开条目清空 comment
    ok, notes, pub_id, comment = set_note_public(notes, pub_id, first_id, True)
    assert ok is True
    ok, notes, pub_id, comment = delete_note(notes, pub_id, first_id)
    assert ok is True
    assert pub_id == ""
    assert comment == ""
    assert len(notes) == 1


def test_sync_comment_roundtrip_rename_and_export(tmp_path):
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")

    # 仅有一条本地私密短评时，comment 为空，同步绝不能携带私密内容
    card = GameManager.get_game("CLANNAD")
    ok, notes, pub_id, comment = add_note(card.notes, card.public_note_id, "绝密本地吐槽", False)
    assert ok is True
    GameManager.update_game("CLANNAD", {"notes": notes, "public_note_id": pub_id, "comment": comment})
    saved = GameManager.get_game("CLANNAD")
    assert saved.comment == ""

    local = LocalCollectionState(
        status="completed",
        rating=9,
        comment=saved.comment,
        private_comment=saved.private_comment,
    )
    remote = RemoteCollectionState(platform=PLATFORM_BANGUMI, exists=True, status="completed", rating=9, comment="")
    preview = build_sync_preview(
        platform=PLATFORM_BANGUMI,
        direction=DIRECTION_UPLOAD,
        game_name="CLANNAD",
        remote_id="13",
        local=local,
        remote=remote,
    )
    kwargs = build_bangumi_upload_kwargs(local, remote, preview.selected_fields)
    assert "绝密本地吐槽" not in repr(kwargs)

    # 外部拉取更新 comment -> 自动新建公开条目且保留原有私密条目
    GameManager.update_game("CLANNAD", {"comment": "来自线上的短评"})
    pulled = GameManager.get_game("CLANNAD")
    assert len(pulled.notes) == 2
    assert pulled.comment == "来自线上的短评"

    # 再次拉取更新同一公开条目
    GameManager.update_game("CLANNAD", {"comment": "线上新内容"})
    pulled2 = GameManager.get_game("CLANNAD")
    assert len(pulled2.notes) == 2
    assert pulled2.public_note_id == pulled.public_note_id
    assert pulled2.comment == "线上新内容"

    # 改名保留 notes 和 public_note_id
    GameManager.update_game("CLANNAD", {"name": "CLANNAD HD"})
    renamed = GameManager.get_game("CLANNAD HD")
    assert renamed.public_note_id == pulled.public_note_id
    assert len(renamed.notes) == 2

    # 导出剔除 notes / public_note_id / comment
    exported = GameManager.export_game("CLANNAD HD")
    assert exported["game"]["notes"] == []
    assert exported["game"]["public_note_id"] == ""
    assert exported["game"]["comment"] == ""


def test_game_detail_vm_notes_slots(qapp, tmp_path):
    exe = tmp_path / "g.exe"
    exe.write_bytes(b"exe")
    GameManager.add_game(str(exe), "ATRI", config.NATIVE_PREFIX_NAME, "v27448")

    vm = GameDetailViewModel()
    vm.load("ATRI")
    events: list[bool] = []
    vm.userFieldsChanged.connect(lambda: events.append(True))

    assert vm.addNote("   ", True) is False
    assert vm.addNote("第一条", True) is True
    assert vm.addNote("第二条", False) is True
    items = vm.notes
    assert len(items) == 2
    assert vm.comment == "第一条"
    # 按创建时间倒序
    assert items[0]["text"] == "第二条"
    assert items[0]["isPublic"] is False
    assert items[1]["text"] == "第一条"
    assert items[1]["isPublic"] is True

    second_id = items[0]["id"]
    assert vm.setNotePublic(second_id, True) is True
    assert vm.comment == "第二条"
    assert vm.updateNote(second_id, "第二条改") is True
    assert vm.comment == "第二条改"
    assert vm.deleteNote(second_id) is True
    assert vm.comment == ""
    assert len(vm.notes) == 1
    assert len(events) >= 4

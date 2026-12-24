from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core import config
from core.game_manager import GameManager
from core.metadata.detail import (
    CharacterInfo,
    DetailImage,
    DetailTag,
    GameDetail,
    StaffInfo,
)
from core.metadata.detail_store import DetailStore
from core.settings_manager import SettingsManager
from services.game_metadata_service import GameMetadataService
from viewmodels.game_detail_vm import (
    GameDetailViewModel,
    format_length_text,
    strip_bbcode,
    translate_character_role,
)
from viewmodels.game_editor_vm import GameEditorViewModel


class _FakeVndbSearchWorker(QObject):
    results_ready = Signal(str, list, bool)
    finished = Signal()

    def __init__(self, term: str) -> None:
        super().__init__()
        self.term = term
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True


class _FakeMetaSearchWorker(QObject):
    results_ready = Signal(str, list)
    finished = Signal()

    def __init__(self, source: str, term: str, *, timeout_seconds: int = 10) -> None:
        super().__init__()
        self.source = source
        self.term = term
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True


class _FakeAssetCache(QObject):
    asset_ready = Signal(str, str)
    asset_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.requested: list[tuple[str, str]] = []
        self.cached: dict[str, str] = {}

    def cached_path(self, url: str, category: str = "screenshots") -> str:
        return self.cached.get(url, "")

    def request_asset(self, url: str, category: str = "screenshots") -> str:
        self.requested.append((url, category))
        return self.cached.get(url, "")


def test_strip_bbcode_hides_spoilers_and_converts_links():
    raw = (
        "Hello [b]world[/b] [url=https://example.com]link[/url]. "
        "[spoiler]secret ending[/spoiler]\n\n\n[i]end[/i]"
    )
    hidden, has_spoiler = strip_bbcode(raw, show_spoilers=False)
    assert has_spoiler is True
    assert "secret ending" not in hidden
    assert "Hello world link." in hidden
    assert "[b]" not in hidden and "[url=" not in hidden
    assert "end" in hidden

    shown, has_spoiler2 = strip_bbcode(raw, show_spoilers=True)
    assert has_spoiler2 is True
    assert "secret ending" in shown


def test_translate_role_and_format_length():
    tr = lambda s: f"TR:{s}"
    assert translate_character_role("main", tr) == "TR:Protagonist"
    assert translate_character_role("primary", tr) == "TR:Main Character"
    assert translate_character_role("side", tr) == "TR:Side Character"
    assert translate_character_role("appears", tr) == "TR:Appears"
    assert translate_character_role("主角", tr) == "TR:Protagonist"
    assert translate_character_role("配角", tr) == "TR:Side Character"
    assert translate_character_role("客串", tr) == "TR:Appears"

    assert format_length_text(780, 2, tr) == "TR:~{0}h".format(13)
    assert format_length_text(135, 0, tr) == "TR:~{0}h {1}m".format(2, 15)
    assert format_length_text(45, 0, tr) == "TR:~{0}m".format(45)
    assert format_length_text(0, 3, tr) == "TR:Medium (10 - 30h)"
    assert format_length_text(0, 0, tr) == ""


def test_detail_vm_lazy_assets_revision_spoilers_and_staff_dedup(qapp, tmp_path):
    store = DetailStore(base_dir=tmp_path / "details")
    detail = GameDetail(
        descriptions={"vndb": "Intro [spoiler]twist[/spoiler]"},
        ratings={"vndb": 8.2, "bangumi": 7.9},
        release_date="2020-06-18",
        length_minutes=600,
        engine="KiriKiri",
        tags=[
            DetailTag(name="Sci-Fi", spoiler=0, sensitive=False),
            DetailTag(name="Plot Twist", spoiler=2, sensitive=False),
            DetailTag(name="Gore", spoiler=0, sensitive=True),
        ],
        characters=[
            CharacterInfo(
                source="vndb",
                id="c1",
                name="Atri",
                role="main",
                voice_actors=["Akao Hikaru"],
                description="Robot [spoiler]true purpose[/spoiler].",
                image=DetailImage(url="https://img/c1.jpg", sensitive=True),
            )
        ],
        staff=[
            StaffInfo(source="vndb", id="s1", name="Konno", role="scenario", note="Lead"),
            StaffInfo(source="vndb", id="s1b", name="Konno", role="scenario", note="Lead"),
            StaffInfo(source="vndb", id="s2", name="Yusano", role="chardesign"),
            StaffInfo(source="vndb", id="s3", name="Tester", role="qa"),
        ],
        screenshots=[
            DetailImage(url="https://img/s1.jpg", sensitive=False),
            DetailImage(url="https://img/s2.jpg", sensitive=True),
        ],
    )
    did = store.save("", detail)
    GameManager.add_game("/games/atri.exe", "ATRI", config.NATIVE_PREFIX_NAME, "v27448")
    GameManager.update_game("ATRI", {"detail_id": did})
    GameManager.add_game("/games/other.exe", "Other", config.NATIVE_PREFIX_NAME, "")

    settings = SettingsManager()
    settings.set(
        config.USER_CONF_METADATA,
        {
            **settings.get(config.USER_CONF_METADATA, {}),
            config.USER_CONF_METADATA_BLUR_SENSITIVE: True,
        },
    )
    cache = _FakeAssetCache()
    meta_svc = GameMetadataService()
    vm = GameDetailViewModel(
        detail_store=store,
        metadata_service=meta_svc,
        asset_cache=cache,
        settings=settings,
    )
    try:
        detail_emits = []
        vm.detailChanged.connect(lambda: detail_emits.append(1))
        vm.load("ATRI")

        # 未打开分页时不请求缓存；角色简介默认隐藏剧透
        assert cache.requested == []
        assert vm.hasDetail is True
        assert vm.hiddenTagCount == 2
        assert [t["name"] for t in vm.detailTags if not t["hidden"]] == ["Sci-Fi"]
        assert [t["hidden"] for t in vm.detailTags] == [False, True, True]
        emits_before = len(detail_emits)
        vm.setShowSpoilerTags(True)
        assert vm.showSpoilerTags is True
        assert len(detail_emits) == emits_before
        assert "twist" not in vm.descriptionText
        assert vm.characters[0]["hasSpoiler"] is True
        assert "true purpose" not in vm.characters[0]["description"]
        assert "true purpose" in vm.characters[0]["descriptionFull"]
        assert vm.isCharacterSpoilerRevealed("c1") is False
        vm.setCharacterSpoilerRevealed("c1", True)
        assert vm.isCharacterSpoilerRevealed("c1") is True

        # 制作人员按 (职位, 名字, 备注) 去重，且支持 chardesign / qa
        staff_map = {g["role"]: g["members"] for g in vm.staffGroups}
        assert len(staff_map["Scenario"]) == 1
        assert "Character Design" in staff_map
        assert "QA" in staff_map

        # 单张图下载完成仅递增 assetRevision，不触发 detailChanged 重建模型
        emits_before = len(detail_emits)
        rev_before = vm.assetRevision
        vm.requestCharacterImages()
        assert cache.requested == [("https://img/c1.jpg", "characters")]
        cache.asset_ready.emit("https://img/c1.jpg", str(tmp_path / "c1.jpg"))
        assert len(detail_emits) == emits_before
        assert vm.assetRevision > rev_before
        assert vm.imageState("https://img/c1.jpg", "", True, "characters")["blurred"] is True
        vm.revealImage("https://img/c1.jpg")
        assert vm.imageState("https://img/c1.jpg", "", True, "characters")["blurred"] is False

        vm.requestScreenshots()
        assert ("https://img/s1.jpg", "screenshots") in cache.requested
        cache.asset_failed.emit("https://img/s1.jpg")
        assert vm.imageState("https://img/s1.jpg", "", False, "screenshots")["failed"] is True

        # 元数据更新后重置请求标记与失败记录
        cache.requested.clear()
        meta_svc.metadata_updated.emit("ATRI")
        assert vm.imageState("https://img/s1.jpg", "", False, "screenshots")["failed"] is False
        vm.requestScreenshots()
        assert ("https://img/s1.jpg", "screenshots") in cache.requested

        # 切换游戏重置揭示状态
        vm.load("Other")
        assert vm.hasDetail is False
        assert vm.isImageRevealed("https://img/c1.jpg") is False
        assert vm.isCharacterSpoilerRevealed("c1") is False
    finally:
        vm.dispose()


def test_detail_vm_rename_event_and_refresh_preserve_unsaved_comment(qapp, tmp_path):
    store = DetailStore(base_dir=tmp_path / "details")
    meta_svc = GameMetadataService()
    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")

    vm = GameDetailViewModel(detail_store=store, metadata_service=meta_svc)
    try:
        vm.load("Alpha")
        vm.setMyRating(12)
        assert vm.myRating == 10
        assert GameManager.get_game("Alpha").my_rating == 10
        vm.setMyRating(0)
        assert GameManager.get_game("Alpha").my_rating == 0

        vm.setPrivateComment(True)
        assert GameManager.get_game("Alpha").private_comment is True

        # 多条短评增删改与公开唯一
        assert vm.addNote("First note", True) is True
        assert vm.addNote("Second note", False) is True
        assert len(vm.notes) == 2
        assert vm.comment == "First note"
        first_id = next(n["id"] for n in vm.notes if n["text"] == "First note")
        second_id = next(n["id"] for n in vm.notes if n["text"] == "Second note")
        assert vm.setNotePublic(second_id, True) is True
        assert vm.comment == "Second note"
        assert sum(1 for n in vm.notes if n["isPublic"]) == 1

        # 经 GameManager.update_game 改名时同步跟随，后续短评操作写入新名
        GameManager.update_game("Alpha", {"name": "AlphaRenamed"})
        assert vm.gameName == "AlphaRenamed"
        assert vm.updateNote(first_id, "Renamed note") is True
        assert any(n["text"] == "Renamed note" for n in GameManager.get_game("AlphaRenamed").notes)

        assert vm.deleteNote(second_id) is True
        assert vm.comment == ""
        assert len(GameManager.get_game("AlphaRenamed").notes) == 1

        vm.load("Beta")
        assert vm.comment == ""
        assert vm.notes == []
    finally:
        vm.dispose()


def test_detail_vm_match_sheet_keyword_search_and_sgdb_preserved(qapp, tmp_path):
    store = DetailStore(base_dir=tmp_path / "details")
    meta_svc = GameMetadataService()
    apply_calls = []
    meta_svc.apply_match = lambda name, **kw: (apply_calls.append((name, kw)), True)[1]

    GameManager.add_game("/games/a.exe", "GameA", config.NATIVE_PREFIX_NAME, "sgdb12345")
    GameManager.add_game("/games/b.exe", "GameB", config.NATIVE_PREFIX_NAME, "v2")

    workers: list[_FakeVndbSearchWorker] = []

    def _vndb_factory(term: str):
        w = _FakeVndbSearchWorker(term)
        workers.append(w)
        return w

    vm = GameDetailViewModel(
        detail_store=store,
        metadata_service=meta_svc,
        vndb_search_factory=_vndb_factory,
        metadata_search_factory=_FakeMetaSearchWorker,
    )
    try:
        vm.load("GameA")
        vm.openMatchSheet()
        assert vm.matchInputs["vndb"] == ""
        assert vm.matchReplaceCover is False
        assert vm.submitMatch() is True
        assert len(apply_calls) == 1
        name, kw = apply_calls[0]
        assert name == "GameA"
        assert kw["source_ids"] == {"bangumi": "", "ymgal": ""}
        assert kw["replace_cover"] is False
        assert kw["fetch"] is True

        # 非 ID/网址文本提示并用于关键词搜索，空结果置 searchDone
        vm.setMatchInput("vndb", "ATRI Moments")
        assert "Search" in vm.matchErrors["vndb"]
        assert vm.submitMatch() is False
        vm.startSearch("vndb", "")
        assert workers[-1].term == "ATRI Moments"
        workers[-1].results_ready.emit("ATRI Moments", [], False)
        assert vm.searchDone["vndb"] is True
        assert vm.searchResults["vndb"] == []

        # 搜索标题优先于游戏名
        vm.clearSourceInput("vndb")
        vm.setMatchSearchTitle("Custom Title")
        vm.startSearch("vndb", "")
        assert workers[-1].term == "Custom Title"

        # 搜索防串扰：切换游戏后旧搜索结果被丢弃
        vm.startSearch("vndb", "GameA")
        old_worker = workers[-1]
        vm.load("GameB")
        old_worker.results_ready.emit("GameA", [{"id": "v999", "title": "Stale"}], False)
        assert vm.searchResults["vndb"] == []
    finally:
        vm.dispose()


def test_detail_vm_draft_locks_sources_unlink_date_and_fetch_rules(qapp, tmp_path):
    store = DetailStore(base_dir=tmp_path / "details")
    detail = GameDetail(
        descriptions={"vndb": "VNDB desc", "bangumi": "Bangumi desc"},
        source_values={
            "original_title": {"vndb": "VNDB Orig", "bangumi": "BGM Orig"},
            "developers": {"vndb": ["Key"]},
            "release_date": {"vndb": "2020-06-18"},
            "tags": {"vndb": []},
        },
        release_date="2020-06-18",
        engine="KiriKiri",
    )
    did = store.save("", detail)
    GameManager.add_game("/games/draft.exe", "DraftGame", config.NATIVE_PREFIX_NAME, "v1")
    GameManager.update_game("DraftGame", {"detail_id": did, "bangumi": "297264"})

    meta_svc = GameMetadataService()
    apply_calls = []
    meta_svc.apply_match = lambda name, **kw: (apply_calls.append((name, kw)), True)[1]

    vm = GameDetailViewModel(detail_store=store, metadata_service=meta_svc)
    try:
        vm.load("DraftGame")
        vm.openMatchSheet()

        # 取消/关闭草稿不落盘
        vm.setFieldValue("engine", "Unity")
        vm.closeMatchSheet()
        assert GameManager.get_game("DraftGame").meta_locks == {}

        # 重新打开：切到编辑资料页，未改动时 fetch=False
        vm.openMatchSheet()
        vm.setMatchTab(1)
        assert vm.matchWillFetch is False

        # 修改值自动上锁，仅改普通字段 fetch=False
        vm.setFieldValue("original_title", "Custom Orig")
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["original_title"]["locked"] is True
        assert fields["original_title"]["value"] == "Custom Orig"
        assert vm.matchWillFetch is False

        # 锁定状态选来源被忽略
        vm.setFieldSource("original_title", "bangumi")
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["original_title"]["selectedSource"] == ""

        # 解锁恢复来源数据
        vm.setFieldLocked("original_title", False)
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["original_title"]["locked"] is False
        assert fields["original_title"]["value"] == "VNDB Orig"

        # 选来源不上锁
        vm.setFieldSource("original_title", "bangumi")
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["original_title"]["locked"] is False
        assert fields["original_title"]["selectedSource"] == "bangumi"
        assert fields["original_title"]["value"] == "BGM Orig"

        # 非法日期报错并阻止提交
        vm.setFieldValue("release_date", "2020-13-40")
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["release_date"]["error"] != ""
        assert vm.submitMatch() is False
        assert apply_calls == []
        vm.setFieldLocked("release_date", False)

        # 不关联往返：清空 ID 并锁定 -> 取消锁定后 ID 保持空
        vm.setSourceUnlinked("bangumi", True)
        assert vm.matchInputs["bangumi"] == ""
        assert vm.matchLockedSources["bangumi"] is True
        assert vm.matchWillFetch is True
        vm.setSourceUnlinked("bangumi", False)
        assert vm.matchInputs["bangumi"] == ""
        assert vm.matchLockedSources["bangumi"] is False

        # 搜索标题变化触发 fetch=True；封面锁定禁用替换封面
        vm.setMatchSearchTitle("New Search")
        assert vm.matchWillFetch is True
        vm.setFieldValue("cover", "/tmp/x.png")
        assert vm.matchCoverLocked is True
        vm.setMatchReplaceCover(True)
        assert vm.matchReplaceCover is False

        # 验证解锁无源数据的字段会触发 fetch=True
        GameManager.update_game("DraftGame", {"meta_locks": {"tags": ["ManualTag"]}})
        vm.load("DraftGame")
        vm.openMatchSheet()
        vm.setMatchTab(1)
        assert vm.matchWillFetch is False
        vm.setFieldLocked("tags", False)
        assert vm.matchWillFetch is True
    finally:
        vm.dispose()


def test_detail_vm_local_image_copy_conflict_banner_fallback_and_unmatched(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage

    src_dir = tmp_path / "user_imgs"
    src_dir.mkdir()
    covers_dir = tmp_path / "covers"
    covers_dir.mkdir()

    def _make_png(path, color_hex):
        img = QImage(32, 32, QImage.Format.Format_ARGB32)
        img.fill(QColor(color_hex))
        img.save(str(path), "PNG")
        return path

    img1 = _make_png(src_dir / "cover.png", "#ff0000")
    img2 = _make_png(covers_dir / "local-NoVndb-x-cover_p.png", "#00ff00")
    bad_file = src_dir / "broken.png"
    bad_file.write_bytes(b"not an image")

    settings = SettingsManager()
    settings.set(config.USER_CONF_COVERS_PATH, str(covers_dir))

    store = DetailStore(base_dir=tmp_path / "details")
    auto_banner = _make_png(tmp_path / "auto_banner.png", "#0000ff")
    did = store.save("", GameDetail(banner=GameDetail().banner.__class__(local_path=str(auto_banner))))
    GameManager.add_game("/games/nv.exe", "NoVndb", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("NoVndb", {"detail_id": did})

    meta_svc = GameMetadataService()
    apply_calls = []
    meta_svc.apply_match = lambda name, **kw: (apply_calls.append((name, kw)), True)[1]

    vm = GameDetailViewModel(detail_store=store, metadata_service=meta_svc, settings=settings)
    try:
        vm.load("NoVndb")

        # 锁定横幅路径不存在时回退到自动横幅
        GameManager.update_game("NoVndb", {"meta_locks": {"banner": str(tmp_path / "missing.png")}})
        vm.refresh()
        assert str(auto_banner) in vm.bannerUrl
        assert vm.bannerIsFallbackCover is False

        # 无效图片报错且不提交
        vm.openMatchSheet()
        vm.pickLocalImage("cover", bad_file.as_uri())
        fields = {f["key"]: f for f in vm.matchFields}
        assert fields["cover"]["error"] != ""

        # 有效图片提交时复制到 covers 目录且不删除原图
        vm.pickLocalImage("cover", img1.as_uri())
        assert vm.submitMatch() is True
        assert img1.exists()
        copied_path = apply_calls[0][1]["locks"]["cover"]
        assert str(covers_dir) in copied_path
        assert copied_path != str(img2)

        # 同名不同内容文件冲突避开
        other_src = tmp_path / "other_src"
        other_src.mkdir()
        same_name = _make_png(other_src / "cover.png", "#123456")
        vm.openMatchSheet()
        vm.pickLocalImage("cover", same_name.as_uri())
        assert vm.submitMatch() is True
        copied_path_2 = apply_calls[1][1]["locks"]["cover"]
        assert copied_path_2 != copied_path

        # sources_unmatched 先于 metadata_updated 发出时提示不得被冲掉
        meta_svc.sources_unmatched.emit(
            "NoVndb",
            [{"source": "bangumi", "reason": "no_match"}, {"source": "ymgal", "reason": "search_error"}],
        )
        meta_svc.metadata_updated.emit("NoVndb")
        assert "Bangumi" in vm.unmatchedWarningText
        assert "Ymgal" in vm.unmatchedWarningText

        # 再次抓取时清除
        meta_svc.fetch_state_changed.emit("NoVndb", True)
        assert vm.unmatchedWarningText == ""
    finally:
        vm.dispose()


def test_game_editor_preserves_external_fields_and_discards_old_vndb_detail(qapp):
    meta_svc = GameMetadataService()
    fetch_calls = []
    discard_calls = []
    meta_svc.fetch_vndb = lambda *args, **kw: fetch_calls.append(args)
    meta_svc.discard_source_detail = lambda name, sources: discard_calls.append((name, set(sources)))

    GameManager.add_game("/games/a.exe", "KeepFields", config.NATIVE_PREFIX_NAME, "v1")
    editor = GameEditorViewModel(metadata_service=meta_svc)
    editor.load("KeepFields")

    GameManager.update_game(
        "KeepFields",
        {
            "detail_id": "0" * 32,
            "my_rating": 9,
            "comment": "Saved externally",
            "private_comment": True,
            "bangumi": "297264",
            "ymgal": "12345",
            "ogtitle": "原题",
            "vndb": "v27448",
            "cover_path": "/covers/manual.png",
            "cover_source_url": "https://example.com/c.png",
            "layout_path": "/covers/banner.png",
            "layout_source_url": "https://example.com/b.png",
        },
    )

    editor.set_path("/games/updated.exe")
    editor.flush()
    editor._perform_save()

    saved = GameManager.get_game("KeepFields")
    assert saved.path == "/games/updated.exe"
    assert saved.detail_id == "0" * 32
    assert saved.my_rating == 9
    assert saved.comment == "Saved externally"
    assert saved.private_comment is True
    assert saved.bangumi == "297264"
    assert saved.ymgal == "12345"
    assert saved.ogtitle == "原题"
    assert saved.vndb == "v27448"
    assert saved.cover_path == "/covers/manual.png"
    assert saved.layout_path == "/covers/banner.png"
    assert fetch_calls == []
    assert discard_calls == []

    # _text_edit_pending 为 True 时 metadata_updated 不得覆盖正在输入的 metadataId
    editor.set_metadata_id("v999")
    editor.textEdited()
    editor.editingFinished()
    meta_svc.metadata_updated.emit("KeepFields")
    assert editor.metadataId == "v999"

    # 用户明确修改 metadataId（包括清空或改成 sgdb）时清理旧 vndb 资料
    editor.flush()
    assert ("KeepFields", {"vndb"}) in discard_calls
    discard_calls.clear()
    editor.set_metadata_id("")
    editor.textEdited()
    editor.editingFinished()
    editor.flush()
    assert discard_calls == [("KeepFields", {"vndb"})]


def test_detail_vm_keeps_names_containing_commas(qapp):
    GameManager.add_game("/games/comma.exe", "Comma", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Comma", {"developers": ["Foo Co., Ltd.", "Bar"]})
    vm = GameDetailViewModel()
    try:
        vm.load("Comma")
        vm.openMatchSheet()
        vm.setFieldLocked("developers", True)
        assert vm._draft_locks["developers"] == ["Foo Co., Ltd.", "Bar"]
        vm.setFieldValue("developers", "Foo Co., Ltd., Bar，Baz")
        assert vm._draft_locks["developers"] == ["Foo Co., Ltd.", "Bar", "Baz"]
    finally:
        vm.dispose()

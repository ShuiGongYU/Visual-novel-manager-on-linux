from PySide6.QtCore import QUrl

from core import config
from core.folder_manager import FAVORITES_ID
from core.game_manager import GameManager
from viewmodels.collections_vm import CollectionsViewModel
from viewmodels.language_manager import LanguageManager
from viewmodels.library_vm import LibraryViewModel


def _role_map(model):
    return {name.decode(): role for role, name in model.roleNames().items()}


def _collection_rows(vm: CollectionsViewModel) -> list[dict]:
    model = vm.collectionsModel
    roles = _role_map(model)
    out = []
    for row in range(model.rowCount()):
        idx = model.index(row, 0)
        out.append({k: model.data(idx, r) for k, r in roles.items()})
    return out


def _game_rows(vm: CollectionsViewModel) -> list[str]:
    model = vm.currentGamesModel
    roles = _role_map(model)
    return [model.data(model.index(r, 0), roles["name"]) for r in range(model.rowCount())]


def test_collections_vm_favorites_cover_and_retranslate(qapp, tmp_path):
    cover_g1 = tmp_path / "g1.png"
    cover_g1.write_bytes(b"g1")
    custom = tmp_path / "custom.png"
    custom.write_bytes(b"custom")

    exe = tmp_path / "game.exe"
    exe.write_bytes(b"1")
    GameManager.add_game(str(exe), "Game1", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game("Game1", {"cover_path": str(cover_g1)})
    GameManager.add_game(str(exe), "Game2", config.NATIVE_PREFIX_NAME, "v5")

    lib = LibraryViewModel()
    vm = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=tmp_path / "ui.ini")

    rows = _collection_rows(vm)
    assert len(rows) == 1
    assert rows[0]["collectionId"] == FAVORITES_ID
    assert rows[0]["isBuiltin"] is True
    assert rows[0]["canMoveUp"] is False
    assert rows[0]["canMoveDown"] is False

    # toggleFavorite 与自动封面回退（取第一个有封面的游戏）
    assert lib.menuStateFor("Game1")["isFavorite"] is False
    assert vm.toggleFavorite("Game1") is True
    assert lib.menuStateFor("Game1")["isFavorite"] is True
    rows = _collection_rows(vm)
    assert rows[0]["count"] == 1
    assert rows[0]["coverUrl"].toLocalFile() == str(cover_g1.resolve())

    # 设置自定义封面优先，清除后回退到自动封面
    assert vm.setCover(FAVORITES_ID, QUrl.fromLocalFile(str(custom)).toString()) is True
    rows = _collection_rows(vm)
    assert str(config.COLLECTION_COVERS_DIR) in rows[0]["coverUrl"].toLocalFile()
    assert vm.clearCover(FAVORITES_ID) is True
    rows = _collection_rows(vm)
    assert rows[0]["coverUrl"].toLocalFile() == str(cover_g1.resolve())

    # 语言切换刷新内置名称
    lang = LanguageManager.get_instance(qapp)
    lang.apply("zh_CN")
    try:
        rows_zh = _collection_rows(vm)
        assert rows_zh[0]["name"] == "我喜欢的游戏"
    finally:
        lang.apply("en")
    assert _collection_rows(vm)[0]["name"] == "Favorite Games"


def test_collections_vm_search_reorder_and_view_mode_persistence(qapp, tmp_path):
    ui_file = tmp_path / "ui.ini"
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"1")
    for g in ("Alpha", "Beta", "Gamma"):
        GameManager.add_game(str(exe), g, config.NATIVE_PREFIX_NAME, "v4")

    lib = LibraryViewModel(ui_settings_file=ui_file)
    vm = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=ui_file)

    cid = vm.create("Tearjerkers", "Emotional works")
    assert cid
    vm.updateDetails(cid, "Drama", "Best stories")
    vm.currentId = cid
    assert vm.currentCollection["name"] == "Drama"
    assert vm.currentCollection["description"] == "Best stories"

    # viewMode 持久化且忽略非法值
    assert vm.viewMode == "wall"
    vm.viewMode = "invalid"
    assert vm.viewMode == "wall"
    vm.viewMode = "split"
    assert vm.viewMode == "split"
    assert vm.sidebarCollapsed is False
    vm.sidebarCollapsed = True
    vm2 = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=ui_file)
    assert vm2.viewMode == "split"
    assert vm2.sidebarCollapsed is True
    vm2.sidebarCollapsed = False
    vm3 = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=ui_file)
    assert vm3.sidebarCollapsed is False

    # 添加游戏（包含不存在的成员过滤但不删除存储）
    vm._folder_mgr.set_games(cid, ["Alpha", "Ghost", "Beta", "Gamma"])
    vm.refresh()
    assert _game_rows(vm) == ["Alpha", "Beta", "Gamma"]
    assert "Ghost" in next(f for f in vm._folder_mgr.list_folders() if f["id"] == cid)["games"]

    # 搜索时禁用重排
    assert vm.canReorderGames is True
    vm.searchText = "be"
    assert vm.canReorderGames is False
    assert _game_rows(vm) == ["Beta"]
    assert vm.moveGame(cid, "Beta", 0) is False

    # 清空搜索后可重排
    vm.searchText = ""
    assert vm.canReorderGames is True
    assert vm.moveGame(cid, "Gamma", 0) is True
    assert _game_rows(vm) == ["Gamma", "Alpha", "Beta"]

    # currentId 为空时搜索过滤收藏夹名称
    vm.currentId = ""
    vm.searchText = "dra"
    assert [r["collectionId"] for r in _collection_rows(vm)] == [cid]
    vm.searchText = ""

    # 游戏改名/删除同步刷新
    GameManager.update_game("Gamma", {"name": "Gamma HD"})
    lib.refresh()
    vm.currentId = cid
    assert _game_rows(vm) == ["Gamma HD", "Alpha", "Beta"]
    GameManager.delete_game("Alpha")
    lib.refresh()
    assert _game_rows(vm) == ["Gamma HD", "Beta"]


def test_collections_and_library_bidirectional_sync(qapp, tmp_path):
    lib = LibraryViewModel(ui_settings_file=tmp_path / "ui.ini")
    vm = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=tmp_path / "ui.ini")
    lib.foldersChanged.connect(vm.refresh)
    vm.foldersChanged.connect(lib.syncFolders)

    # Collections -> Library
    cid = vm.create("FromCollections")
    assert any(f["id"] == cid for f in lib.menuStateFor("Alpha")["allFolders"])

    # Library -> Collections
    fid = lib.createFolder("FromLibrary")
    assert any(r["collectionId"] == fid for r in _collection_rows(vm))

    # 错误信号
    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))
    assert vm.remove(FAVORITES_ID) is False
    assert len(errors) == 1


def test_collections_vm_updates_models_incrementally(qapp, tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"1")
    for g in ("Alpha", "Beta", "Gamma"):
        GameManager.add_game(str(exe), g, config.NATIVE_PREFIX_NAME, "v4")
    lib = LibraryViewModel(ui_settings_file=tmp_path / "ui.ini")
    vm = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=tmp_path / "ui.ini")
    cid = vm.create("List")
    vm._folder_mgr.set_games(cid, ["Ghost", "Alpha", "Beta", "Gamma"])
    vm.refresh()
    vm.searchText = "li"
    vm.currentId = cid
    assert vm.searchText == ""
    assert _game_rows(vm) == ["Alpha", "Beta", "Gamma"]

    resets, changed = [], []
    for model in (vm.collectionsModel, vm.currentGamesModel):
        model.modelReset.connect(lambda: resets.append(1))
    vm.currentGamesModel.dataChanged.connect(lambda top, *_: changed.append(top.row()))

    # 运行状态变化只刷新对应行
    lib._list_model.setRunning("Beta", True)
    assert changed == [1]

    # 失效成员不影响拖动目标位置
    assert vm.moveGame(cid, "Gamma", 1) is True
    assert _game_rows(vm) == ["Alpha", "Gamma", "Beta"]
    assert vm.moveGame(cid, "Alpha", 2) is True
    assert _game_rows(vm) == ["Gamma", "Beta", "Alpha"]
    assert vm.removeGame(cid, "Beta") is True
    assert _game_rows(vm) == ["Gamma", "Alpha"]
    assert resets == []


def test_collections_picker_keeps_manual_order(qapp, tmp_path):
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"1")
    for g in ("Alpha", "Beta", "Delta", "Gamma"):
        GameManager.add_game(str(exe), g, config.NATIVE_PREFIX_NAME, "v4")
    lib = LibraryViewModel(ui_settings_file=tmp_path / "ui.ini")
    vm = CollectionsViewModel(game_list_model=lib._list_model, ui_settings_file=tmp_path / "ui.ini")
    cid = vm.create("Order")
    vm._folder_mgr.set_games(cid, ["Gamma", "Ghost", "Beta", "Alpha"])
    vm.refresh()

    # 取消 Beta、勾选 Delta：原顺序与失效成员不变，新成员追加
    vm.openPicker(cid)
    vm.togglePickerRow(1)
    vm.togglePickerRow(2)
    assert vm.commitPicker() is True
    stored = next(f for f in vm._folder_mgr.list_folders() if f["id"] == cid)["games"]
    assert stored == ["Gamma", "Ghost", "Alpha", "Delta"]

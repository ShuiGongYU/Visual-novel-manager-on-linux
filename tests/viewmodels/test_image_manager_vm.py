from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QImage

from core import config
from core.game_manager import GameManager
from core.steamgrid_manager import SteamGridDbManager
from core.system_utils import SystemUtils
from viewmodels.image_manager_vm import ImageManagerModel


def _write_png(path: Path, color: str = "#3498db", width: int = 20, height: int = 30) -> str:
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    assert img.save(str(path), "PNG")
    return str(path)


class _FakeVndbImagesWorker(QObject):
    images_ready = Signal(list)
    finished = Signal()

    def __init__(self, vndb_id, main_cover_url=None):
        super().__init__()
        self.vndb_id = vndb_id
        self.main_cover_url = main_cover_url
        self.cancelled = False
        self.started = False

    def cancel(self):
        self.cancelled = True

    def start(self):
        self.started = True


class _FakeSgdbImagesWorker(QObject):
    images_ready = Signal(list, list)
    finished = Signal()

    def __init__(self, game_id, game_name, api_key=""):
        super().__init__()
        self.game_id = game_id
        self.game_name = game_name
        self.api_key = api_key
        self.cancelled = False
        self.started = False

    def cancel(self):
        self.cancelled = True

    def start(self):
        self.started = True


def test_image_manager_roles_preselect_stale_discard_and_unreadable_filter(
    qapp, tmp_path, monkeypatch
):
    vndb_workers: list[_FakeVndbImagesWorker] = []
    sgdb_workers: list[_FakeSgdbImagesWorker] = []

    def _make_vndb_w(*args, **kwargs):
        w = _FakeVndbImagesWorker(*args, **kwargs)
        vndb_workers.append(w)
        return w

    def _make_sgdb_w(*args, **kwargs):
        w = _FakeSgdbImagesWorker(*args, **kwargs)
        sgdb_workers.append(w)
        return w

    monkeypatch.setattr("viewmodels.image_manager_vm.VndbReleaseImagesWorker", _make_vndb_w)
    monkeypatch.setattr("viewmodels.image_manager_vm.SteamGridDbImagesWorker", _make_sgdb_w)
    monkeypatch.setattr(SteamGridDbManager, "_get_api_key", staticmethod(lambda: "sgdb-key"))

    existing_cover = _write_png(tmp_path / "existing.png", "#111111")
    candidate_cover = _write_png(tmp_path / "cand_cover.png", "#111111")
    candidate_2 = _write_png(tmp_path / "cand2.png", "#222222")
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not a real image")

    GameManager.add_game("/games/a.exe", "CLANNAD", config.NATIVE_PREFIX_NAME, "v4")
    GameManager.update_game(
        "CLANNAD",
        {"cover_path": existing_cover, "cover_source_url": "https://vndb.org/img/1.png"},
    )
    card = GameManager.get_game("CLANNAD")

    vm = ImageManagerModel(card_getter=lambda: card)
    vm.open()
    assert vm.vndbStatus == "Search VNDB releases"
    assert vm.coverPreviewUrl.endswith("existing.png")

    # 连续选两次 VNDB 补全项：第一个的过期回调应丢弃
    vm.vndbSuggestions._set_results(
        [{"title": "Old", "id": "v1", "thumbUrl": "", "data": {"id": "v1", "image": {}}}]
    )
    vm.selectVndbSuggestion(0)
    vm.vndbSuggestions._set_results(
        [{"title": "New", "id": "v4", "thumbUrl": "", "data": {"id": "v4", "image": {}}}]
    )
    vm.selectVndbSuggestion(0)
    assert len(vndb_workers) == 2
    assert vndb_workers[0].cancelled is True

    vndb_workers[0].images_ready.emit(
        [{"local_path": candidate_2, "url": "https://vndb.org/img/old.png"}]
    )
    assert vm.vndbImages == []

    # 不可读图片被 QImageReader 过滤；matching source_url 自动预选为竖版封面(1)
    vndb_workers[1].images_ready.emit(
        [
            {"local_path": str(broken), "url": "https://vndb.org/img/bad.png"},
            {"local_path": candidate_cover, "url": "https://vndb.org/img/1.png"},
            {"local_path": candidate_2, "url": "https://vndb.org/img/2.png"},
        ]
    )
    assert len(vm.vndbImages) == 2
    assert vm.vndbImages[0]["role"] == 1
    assert vm.vndbImages[1]["role"] == 0

    # SGDB 加载且格式化 meta，角色互斥（设同角色自动清除旧项）
    sgdb_thumb = _write_png(tmp_path / "sgdb.png", "#ff0000", 40, 20)
    vm.sgdbSuggestions._set_results(
        [{"title": "CLANNAD", "id": "99", "thumbUrl": "", "data": {"id": 99, "name": "CLANNAD"}}]
    )
    vm.selectSgdbSuggestion(0)
    sgdb_workers[0].images_ready.emit(
        [{"local_path": sgdb_thumb, "full_url": "https://cdn.sgdb/99.png", "style": "alternate", "author": "alice"}],
        [],
    )
    assert len(vm.sgdbImages) == 1
    assert vm.sgdbImages[0]["meta"] == "alternate · alice"

    # 把第二张 VNDB 图也设为角色 1，旧的第一张角色自动清空为 0
    vm.setRole(vm.vndbImages[1]["key"], 1)
    assert vm.vndbImages[0]["role"] == 0
    assert vm.vndbImages[1]["role"] == 1

    # clearRole / clearAll 清空预览
    vm.setRole(vm.sgdbImages[0]["key"], 2)
    assert vm.layoutPreviewUrl != ""
    vm.clearAll()
    assert vm.coverPreviewUrl == ""
    assert vm.layoutPreviewUrl == ""

    # 关闭时取消残余 worker
    vm.close()
    assert vndb_workers[1].cancelled is True
    assert sgdb_workers[0].cancelled is True


def test_image_manager_save_success_and_failure(qapp, tmp_path, monkeypatch):
    saved_dst = _write_png(tmp_path / "saved_v.png", "#00aa00")
    img_path = _write_png(tmp_path / "pick.png", "#00aa00")
    GameManager.add_game("/games/b.exe", "ATRI", config.NATIVE_PREFIX_NAME, "v1")
    card = GameManager.get_game("ATRI")

    vm = ImageManagerModel(card_getter=lambda: card)
    vm.open()
    vm._set_gallery(
        "vndb",
        [
            {
                "key": f"vndb:{img_path}",
                "source": "vndb",
                "local_path": img_path,
                "source_url": "https://vndb.org/img/a.png",
                "game_id": "v1",
                "meta": "",
            }
        ],
    )
    vm.setRole(f"vndb:{img_path}", 1)

    errors = []
    vm.errorOccurred.connect(lambda t, m: errors.append((t, m)))

    # 1. 保存失败应报错且停留在面板
    monkeypatch.setattr(SystemUtils, "save_image_to_covers", staticmethod(lambda *_a, **_kw: ""))
    assert vm.save() is False
    assert errors == [("Image not saved", "Could not save the selected image. Please try again.")]

    # 2. 保存成功应更新 GameManager
    saved_signals = []
    vm.saved.connect(saved_signals.append)
    monkeypatch.setattr(SystemUtils, "save_image_to_covers", staticmethod(lambda *_a, **_kw: saved_dst))
    assert vm.save() is True
    assert saved_signals == ["ATRI"]
    updated = GameManager.get_game("ATRI")
    assert updated.cover_path == saved_dst
    assert updated.cover_source_url == "https://vndb.org/img/a.png"

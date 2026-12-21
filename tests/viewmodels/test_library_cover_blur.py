from pathlib import Path
import time

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from core import config
from core.game_manager import GameManager
from services.cover_blur_service import CoverBlurService
from services.game_process_manager import GameProcessManager
from services.game_session_service import GameSessionService
from viewmodels.library_vm import LibraryViewModel


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _make_cover(path: Path, color: tuple[int, int, int]) -> Path:
    img = QImage(160, 220, QImage.Format.Format_RGB32)
    img.fill(QColor(*color))
    assert img.save(str(path), "PNG")
    return path


def test_selected_cover_blur_url_lazy_async_and_notify(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(GameProcessManager, "_instance", None)
    monkeypatch.setattr(GameSessionService, "_instance", None)

    cover_a = _make_cover(config.COVERS_DIR / "a.png", (210, 70, 90))
    cover_b = _make_cover(config.COVERS_DIR / "b.png", (50, 140, 220))
    GameManager.add_game("/games/a.exe", "Alpha", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Alpha", {"cover_path": str(cover_a)})
    GameManager.add_game("/games/b.exe", "Beta", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("Beta", {"cover_path": str(cover_b)})
    GameManager.add_game("/games/c.exe", "NoCover", config.NATIVE_PREFIX_NAME, "")

    vm = LibraryViewModel()
    # 启动时不预先遍历全部游戏生成缓存
    assert not Path(config.COVER_BLUR_CACHE_DIR).exists() or list(
        Path(config.COVER_BLUR_CACHE_DIR).iterdir()
    ) == []
    assert vm.selectedCoverBlurUrl == ""

    blur_signals = 0

    def _on_blur_changed():
        nonlocal blur_signals
        blur_signals += 1

    vm.selectedCoverBlurUrlChanged.connect(_on_blur_changed)

    # 选中 Alpha：未命中先返回空并触发异步生成
    vm.set_selected_name("Alpha")
    assert vm.selectedCoverBlurUrl == ""
    assert _wait_until(lambda: blur_signals >= 2)
    url_a = vm.selectedCoverBlurUrl
    assert url_a.startswith("file://")
    assert Path(QUrl(url_a).toLocalFile()).is_file()
    assert vm.selectedCoverAccent.alpha() == 255

    # 切换到无封面游戏
    vm.set_selected_name("NoCover")
    assert vm.selectedCoverBlurUrl == ""

    # 切回已缓存游戏直接命中
    vm.set_selected_name("Alpha")
    assert vm.selectedCoverBlurUrl == url_a

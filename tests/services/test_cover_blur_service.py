import os
from pathlib import Path
import time

from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from core import config
from services import cover_blur_service as cbs_mod
from services.cover_blur_service import CoverBlurService


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _make_cover(path: Path, width: int = 240, height: int = 360, top=(220, 60, 90), bottom=(40, 120, 220)) -> Path:
    img = QImage(width, height, QImage.Format.Format_RGB32)
    for y in range(height):
        color = QColor(*top) if y < height // 2 else QColor(*bottom)
        for x in range(width):
            img.setPixelColor(x, y, color)
    assert img.save(str(path), "PNG")
    return path


def test_generate_blur_sync_and_cache_hit(qapp, tmp_path):
    cover = _make_cover(tmp_path / "cover.png")

    first = CoverBlurService.generate_blur_sync(cover)
    assert first
    blur_path = Path(first)
    assert blur_path.is_file()
    assert blur_path.parent == Path(config.COVER_BLUR_CACHE_DIR)

    blurred = QImage(str(blur_path))
    assert not blurred.isNull()
    assert max(blurred.width(), blurred.height()) == 64

    # 边界处的突变色块经过多遍模糊后应平滑过渡
    top_color = blurred.pixelColor(blurred.width() // 2, 0)
    mid_color = blurred.pixelColor(blurred.width() // 2, blurred.height() // 2)
    bottom_color = blurred.pixelColor(blurred.width() // 2, blurred.height() - 1)
    assert top_color.red() > bottom_color.red()
    assert bottom_color.blue() > top_color.blue()
    assert abs(mid_color.red() - top_color.red()) > 5

    old_mtime = blur_path.stat().st_mtime_ns
    second = CoverBlurService.generate_blur_sync(cover)
    assert second == first
    assert blur_path.stat().st_mtime_ns == old_mtime
    assert CoverBlurService.get_cached_url(cover).startswith("file://")


def test_cache_invalidates_when_source_changes(qapp, tmp_path):
    cover = _make_cover(tmp_path / "cover.png", top=(200, 40, 40), bottom=(200, 40, 40))
    first = CoverBlurService.generate_blur_sync(cover)
    assert first

    # 更新文件内容与 mtime
    _make_cover(cover, top=(40, 180, 90), bottom=(40, 180, 90))
    stat = cover.stat()
    os.utime(cover, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))

    assert CoverBlurService.get_cached_path(cover) == ""
    second = CoverBlurService.generate_blur_sync(cover)
    assert second
    assert second != first


def test_invalid_and_missing_sources_fail_gracefully(qapp, tmp_path):
    missing = tmp_path / "does_not_exist.png"
    assert CoverBlurService.generate_blur_sync(missing) == ""
    assert CoverBlurService.get_cached_path(missing) == ""
    assert CoverBlurService.get_cached_url(missing) == ""

    bad = tmp_path / "not_an_image.png"
    bad.write_bytes(b"definitely not a valid image")
    assert CoverBlurService.generate_blur_sync(bad) == ""
    assert CoverBlurService.get_cached_path(bad) == ""

    # 传目录不应抛异常
    assert CoverBlurService.generate_blur_sync(tmp_path) == ""


def test_request_blur_async_emits_ready_and_dedups(qapp, tmp_path, monkeypatch):
    cover = _make_cover(tmp_path / "async_cover.png")
    service = CoverBlurService.get_instance()

    ready_events: list[tuple[str, str]] = []
    failed_events: list[tuple[str, str]] = []
    service.blur_ready.connect(lambda src, dst: ready_events.append((src, dst)))
    service.blur_failed.connect(lambda src, err: failed_events.append((src, err)))

    # 连续请求同一文件只生成一次，首次返回空串
    assert service.request_blur(cover) == ""
    assert service.request_blur(cover) == ""

    assert _wait_until(lambda: len(ready_events) == 1)
    assert failed_events == []
    src, dst = ready_events[0]
    assert Path(src) == cover.resolve()
    assert Path(dst).is_file()

    # 已缓存后立即命中并返回路径
    assert service.request_blur(cover) == dst

    # 坏图异步请求发出 blur_failed
    bad = tmp_path / "bad_async.png"
    bad.write_bytes(b"corrupt")
    assert service.request_blur(bad) == ""
    assert _wait_until(lambda: len(failed_events) == 1)
    assert Path(failed_events[0][0]) == bad.resolve()


def test_prune_orphans_removes_unused_cache_only(qapp, tmp_path):
    keep_cover = _make_cover(tmp_path / "keep.png", top=(100, 120, 220), bottom=(20, 40, 80))
    drop_cover = _make_cover(tmp_path / "drop.png", top=(220, 120, 60), bottom=(80, 40, 20))

    keep_blur = Path(CoverBlurService.generate_blur_sync(keep_cover))
    drop_blur = Path(CoverBlurService.generate_blur_sync(drop_cover))
    non_png = Path(config.COVER_BLUR_CACHE_DIR) / "readme.txt"
    non_png.write_text("keep me", encoding="utf-8")

    removed = CoverBlurService.prune_orphans([keep_cover, tmp_path / "missing.png"])
    assert removed == 1
    assert keep_blur.is_file()
    assert not drop_blur.is_file()
    assert non_png.is_file()


def test_generate_uses_config_cache_dir_and_leaves_no_tmp(qapp, tmp_path, monkeypatch):
    custom_cache = tmp_path / "custom_blur_cache"
    monkeypatch.setattr(config, "COVER_BLUR_CACHE_DIR", custom_cache)
    cover = _make_cover(tmp_path / "custom.png")

    result = CoverBlurService.generate_blur_sync(cover)
    assert result
    assert Path(result).parent == custom_cache
    files = list(custom_cache.iterdir())
    assert len(files) == 1
    assert files[0].suffix == ".png"


def test_render_blur_image_handles_transparent_and_null(qapp):
    assert cbs_mod.render_blur_image(QImage()).isNull()

    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    out = cbs_mod.render_blur_image(img)
    assert not out.isNull()
    assert out.pixelColor(16, 16).alpha() == 255


def test_prune_orphans_safe_in_background_thread(qapp, tmp_path):
    keep_cover = _make_cover(tmp_path / "bg_keep.png")
    drop_cover = _make_cover(tmp_path / "bg_drop.png")
    keep_blur = Path(CoverBlurService.generate_blur_sync(keep_cover))
    drop_blur = Path(CoverBlurService.generate_blur_sync(drop_cover))
    tmp_file = Path(config.COVER_BLUR_CACHE_DIR) / ".inflight.123.tmp.png"
    tmp_file.write_bytes(b"tmp")

    svc = CoverBlurService.get_instance()
    svc.schedule_prune_orphans([keep_cover])

    deadline = time.monotonic() + 3.0
    while drop_blur.exists() and time.monotonic() < deadline:
        QTest.qWait(15)

    assert keep_blur.is_file()
    assert not drop_blur.is_file()
    assert tmp_file.is_file()


def test_delete_while_filtered_keeps_other_games_blur_cache(qapp, tmp_path):
    from core.game_manager import GameManager
    from viewmodels.library_vm import LibraryViewModel

    cover_keep = _make_cover(tmp_path / "keep_filtered.png")
    cover_drop = _make_cover(tmp_path / "drop_filtered.png")
    blur_keep = Path(CoverBlurService.generate_blur_sync(cover_keep))
    blur_drop = Path(CoverBlurService.generate_blur_sync(cover_drop))

    GameManager.add_game("/games/keep.exe", "KeepHidden", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("KeepHidden", {"cover_path": str(cover_keep)})
    GameManager.add_game("/games/drop.exe", "DropVisible", config.NATIVE_PREFIX_NAME, "")
    GameManager.update_game("DropVisible", {"cover_path": str(cover_drop)})

    lib = LibraryViewModel()
    lib.refresh()
    # 搜索过滤掉 KeepHidden，仅保留 DropVisible 后删除 DropVisible
    lib.set_search_text("DropVisible")
    lib._apply_search()
    assert lib.filteredCount == 1

    lib.delete("DropVisible")

    deadline = time.monotonic() + 3.0
    while blur_drop.exists() and time.monotonic() < deadline:
        QTest.qWait(15)

    assert blur_keep.is_file()
    assert not blur_drop.is_file()

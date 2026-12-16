import logging

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor

from viewmodels.icon_provider import IconImageProvider


def _has_transparent_only(image) -> bool:
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() != 0:
                return False
    return True


def _find_opaque_pixel_colors(image) -> list[QColor]:
    colors = []
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            if c.alpha() > 200:
                colors.append(c)
    return colors


def test_requested_size_and_default_size(qapp):
    provider = IconImageProvider()
    out_size = QSize()
    default_img = provider.requestImage("play", out_size, QSize())
    assert default_img.size() == QSize(24, 24)
    assert out_size == QSize(24, 24)

    sized_out = QSize()
    sized_img = provider.requestImage("play", sized_out, QSize(36, 36))
    assert sized_img.size() == QSize(36, 36)
    assert sized_out == QSize(36, 36)


def test_tinted_pixels_and_invalid_color_fallback(qapp, caplog):
    provider = IconImageProvider()
    img = provider.requestImage("play?color=%23FF0000", QSize(), QSize(24, 24))
    opaque = _find_opaque_pixel_colors(img)
    assert len(opaque) > 0
    assert any(c.red() > 200 and c.green() < 30 and c.blue() < 30 for c in opaque)

    with caplog.at_level(logging.WARNING):
        fallback_img = provider.requestImage("play?color=not-a-color", QSize(), QSize(24, 24))
    assert any("非法图标颜色参数" in rec.message for rec in caplog.records)
    fallback_opaque = _find_opaque_pixel_colors(fallback_img)
    assert len(fallback_opaque) > 0
    assert all(c.red() < 20 and c.green() < 20 and c.blue() < 20 for c in fallback_opaque)


def test_unknown_and_invalid_names_return_transparent(qapp, caplog):
    provider = IconImageProvider()

    for bad_name in ("nonexistent-icon", "../etc/passwd", "Play", "", "play.svg"):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            img = provider.requestImage(bad_name, QSize(), QSize(24, 24))
        assert img.size() == QSize(24, 24)
        assert _has_transparent_only(img)
        assert len(caplog.records) >= 1


def test_cache_hit(qapp):
    provider = IconImageProvider()
    img1 = provider.requestImage("play?color=%232563EB", QSize(), QSize(24, 24))
    img2 = provider.requestImage("play?color=%232563EB", QSize(), QSize(24, 24))
    assert img1 is img2

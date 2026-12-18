import logging
import re
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, unquote

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

logger = logging.getLogger(__name__)

_DEFAULT_ICONS_DIR = Path(__file__).resolve().parent.parent / "qml" / "theme" / "icons"
_VALID_NAME_RE = re.compile(r"^[a-z0-9-]+$")
_DEFAULT_SIZE = 24


class IconImageProvider(QQuickImageProvider):
    """按需替换 SVG currentColor 并缓存渲染结果的 QML 图标提供器。"""

    def __init__(self, icons_dir: Optional[Path] = None) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._icons_dir = Path(icons_dir) if icons_dir is not None else _DEFAULT_ICONS_DIR
        self._cache: dict[tuple[str, str, int, int], QImage] = {}

    @staticmethod
    def _resolve_size(requested_size: Optional[QSize]) -> tuple[int, int]:
        if requested_size is None:
            return _DEFAULT_SIZE, _DEFAULT_SIZE
        w = requested_size.width()
        h = requested_size.height()
        if w > 0 and h > 0:
            return w, h
        if w > 0:
            return w, w
        if h > 0:
            return h, h
        return _DEFAULT_SIZE, _DEFAULT_SIZE

    @staticmethod
    def _transparent_image(w: int, h: int) -> QImage:
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        return img

    @staticmethod
    def _parse_color(raw_color: Optional[str]) -> str:
        if raw_color is None:
            return "#000000"
        decoded = unquote(raw_color).strip()
        color = QColor(decoded)
        if not color.isValid():
            logger.warning("非法图标颜色参数 %r，回退到黑色", raw_color)
            return "#000000"
        return color.name(QColor.NameFormat.HexRgb)

    def requestImage(self, id: str, size: Optional[QSize], requestedSize: QSize) -> QImage:
        w, h = self._resolve_size(requestedSize)
        if size is not None:
            size.setWidth(w)
            size.setHeight(h)

        parts = id.split("?", 1)
        name = parts[0]
        if not _VALID_NAME_RE.fullmatch(name):
            logger.warning("非法图标名称: %r", name)
            return self._transparent_image(w, h)

        raw_color: Optional[str] = None
        if len(parts) > 1:
            params = parse_qs(parts[1], keep_blank_values=True)
            values = params.get("color")
            if values:
                raw_color = values[0]
        color_hex = self._parse_color(raw_color)

        cache_key = (name, color_hex, w, h)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        svg_path = self._icons_dir / f"{name}.svg"
        if not svg_path.is_file():
            logger.warning("未找到图标文件: %s", svg_path)
            return self._transparent_image(w, h)

        try:
            svg_text = svg_path.read_text(encoding="utf-8").replace("currentColor", color_hex)
        except OSError as exc:
            logger.warning("读取图标文件失败 %s: %s", svg_path, exc)
            return self._transparent_image(w, h)

        renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
        if not renderer.isValid():
            logger.warning("无效的 SVG 图标: %s", svg_path)
            return self._transparent_image(w, h)

        image = self._transparent_image(w, h)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()

        self._cache[cache_key] = image
        return image

import hashlib
import logging
import re
import urllib.parse
from pathlib import Path
from typing import Any, Optional

import requests

from core import config
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

_MIME_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
    "image/avif": ".avif",
}

_ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".ico", ".avif"}


class AssetDownloader:
    """安全下载导入游戏所需的封面或横幅图片资产。"""

    MAX_IMAGE_BYTES = 25 * 1024 * 1024

    @staticmethod
    def _sanitize_token(value: str, fallback: str, max_len: int = 60) -> str:
        cleaned = re.sub(r"[^\w\-]+", "_", str(value or "").strip()).strip("._-")
        if not cleaned:
            return fallback
        return cleaned[:max_len]

    @staticmethod
    def _infer_extension(content_type: str, url_path: str) -> str:
        if content_type in _MIME_EXT_MAP:
            return _MIME_EXT_MAP[content_type]
        suffix = Path(url_path or "").suffix.lower()
        if suffix in _ALLOWED_IMAGE_EXTS:
            return ".jpg" if suffix == ".jpeg" else suffix
        return ".jpg"

    @staticmethod
    def _read_response_bytes(response: Any, max_bytes: int) -> Optional[bytes]:
        headers = getattr(response, "headers", None) or {}
        raw_len = headers.get("Content-Length") or headers.get("content-length")
        if raw_len is not None:
            try:
                if int(raw_len) > max_bytes:
                    logger.warning("拒绝下载过大的图片资源 (Content-Length=%s)", raw_len)
                    return None
            except (TypeError, ValueError):
                pass

        # 真实 requests.Response 优先流式读取，避免大响应一次性撑爆内存
        if isinstance(response, requests.Response):
            buf = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    logger.warning("图片资源超过体积上限 (%d bytes)，已中止下载", max_bytes)
                    return None
            return bytes(buf)

        raw_content = getattr(response, "content", None)
        if isinstance(raw_content, (bytes, bytearray)):
            if len(raw_content) > max_bytes:
                logger.warning("图片资源超过体积上限 (%d bytes)，已拒绝保存", max_bytes)
                return None
            return bytes(raw_content)

        iter_content = getattr(response, "iter_content", None)
        if callable(iter_content):
            buf = bytearray()
            for chunk in iter_content(chunk_size=65536):
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    logger.warning("图片资源超过体积上限 (%d bytes)，已中止下载", max_bytes)
                    return None
            return bytes(buf)

        return None

    @staticmethod
    def download_image(
        url: str,
        game_name: str,
        slot: str,
        covers_dir: Path | None = None,
        timeout: int = 15,
    ) -> str:
        """校验协议、MIME 类型与体积上限后按哈希命名落盘，失败返回空串。"""
        raw_url = str(url or "").strip()
        if not raw_url:
            return ""

        parsed = urllib.parse.urlparse(raw_url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            logger.warning("拒绝非法协议的图片 URL: %s", raw_url)
            return ""

        target_dir = (
            Path(covers_dir)
            if covers_dir is not None
            else Path(SettingsManager().get(config.USER_CONF_COVERS_PATH, config.COVERS_DIR))
        )

        response: Any = None
        try:
            response = requests.get(raw_url, timeout=timeout, stream=True)
            response.raise_for_status()

            headers = getattr(response, "headers", None) or {}
            raw_ct = headers.get("Content-Type") or headers.get("content-type") or ""
            content_type = str(raw_ct).split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                logger.warning("拒绝非图片 Content-Type (%s): %s", content_type or "<empty>", raw_url)
                return ""

            data = AssetDownloader._read_response_bytes(response, AssetDownloader.MAX_IMAGE_BYTES)
            if not data:
                logger.warning("图片下载内容为空或超出限制: %s", raw_url)
                return ""

            safe_slug = AssetDownloader._sanitize_token(game_name, "game")
            safe_slot = AssetDownloader._sanitize_token(slot, "asset", max_len=24).lower()
            url_hash = hashlib.sha1(raw_url.encode("utf-8")).hexdigest()[:10]
            ext = AssetDownloader._infer_extension(content_type, parsed.path)

            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / f"{safe_slug}_{safe_slot}_{url_hash}{ext}"
            target_path.write_bytes(data)
            return str(target_path)
        except Exception as exc:
            logger.warning("下载图片资源失败 (%s): %s", raw_url, exc)
            return ""
        finally:
            close_fn = getattr(response, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass

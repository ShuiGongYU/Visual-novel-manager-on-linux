import hashlib
from pathlib import Path
from types import SimpleNamespace

from services.importing import asset_downloader
from services.importing.asset_downloader import AssetDownloader


def test_asset_downloader_hash_naming_prevents_overwrite(tmp_path, monkeypatch):
    covers_dir = tmp_path / "covers"

    def _fake_get(url, timeout=15, stream=True):
        return SimpleNamespace(
            headers={"Content-Type": "image/png"},
            content=f"img:{url}".encode("utf-8"),
            raise_for_status=lambda: None,
            close=lambda: None,
        )

    monkeypatch.setattr(asset_downloader.requests, "get", _fake_get)

    # 无文件名扩展名的 URL 也应生成带哈希和推断扩展名的独立文件，不互相覆盖
    url_a = "https://cdn.example.com/artwork?id=1"
    url_b = "https://cdn.example.com/artwork?id=2"
    path_a = Path(AssetDownloader.download_image(url_a, "Game One", "cover", covers_dir=covers_dir))
    path_b = Path(AssetDownloader.download_image(url_b, "Game Two", "cover", covers_dir=covers_dir))
    path_same_url_other_game = Path(
        AssetDownloader.download_image(url_a, "Game Two", "cover", covers_dir=covers_dir)
    )

    assert path_a.is_file()
    assert path_b.is_file()
    assert path_same_url_other_game.is_file()
    assert path_a != path_b
    assert path_a != path_same_url_other_game

    hash_a = hashlib.sha1(url_a.encode("utf-8")).hexdigest()[:10]
    assert path_a.name == f"Game_One_cover_{hash_a}.png"
    assert path_same_url_other_game.name == f"Game_Two_cover_{hash_a}.png"


def test_asset_downloader_rejects_non_image_content_type_and_bad_schemes(tmp_path, monkeypatch):
    covers_dir = tmp_path / "covers"
    called_urls = []

    def _fake_get(url, timeout=15, stream=True):
        called_urls.append(url)
        return SimpleNamespace(
            headers={"Content-Type": "text/html; charset=utf-8"},
            content=b"<html>not an image</html>",
            raise_for_status=lambda: None,
            close=lambda: None,
        )

    monkeypatch.setattr(asset_downloader.requests, "get", _fake_get)

    # 非法协议在请求前就被拦截
    assert AssetDownloader.download_image("file:///etc/passwd", "Game", "cover", covers_dir=covers_dir) == ""
    assert AssetDownloader.download_image("ftp://example.com/a.jpg", "Game", "cover", covers_dir=covers_dir) == ""
    assert AssetDownloader.download_image("javascript:alert(1)", "Game", "cover", covers_dir=covers_dir) == ""
    assert called_urls == []

    # 非 image/* Content-Type 被拦截且不写盘
    assert (
        AssetDownloader.download_image(
            "https://example.com/cover.jpg",
            "Game",
            "cover",
            covers_dir=covers_dir,
        )
        == ""
    )
    assert len(called_urls) == 1
    assert not covers_dir.exists() or list(covers_dir.iterdir()) == []


def test_asset_downloader_rejects_oversized_and_network_errors(tmp_path, monkeypatch):
    covers_dir = tmp_path / "covers"

    def _fake_oversized_get(url, timeout=15, stream=True):
        return SimpleNamespace(
            headers={
                "Content-Type": "image/jpeg",
                "Content-Length": str(AssetDownloader.MAX_IMAGE_BYTES + 1),
            },
            content=b"small",
            raise_for_status=lambda: None,
            close=lambda: None,
        )

    monkeypatch.setattr(asset_downloader.requests, "get", _fake_oversized_get)
    assert (
        AssetDownloader.download_image(
            "https://example.com/big.jpg",
            "Game",
            "cover",
            covers_dir=covers_dir,
        )
        == ""
    )

    def _fake_error_get(url, timeout=15, stream=True):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(asset_downloader.requests, "get", _fake_error_get)
    assert (
        AssetDownloader.download_image(
            "https://example.com/err.jpg",
            "Game",
            "cover",
            covers_dir=covers_dir,
        )
        == ""
    )

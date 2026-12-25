import os
import shutil
import json
import tarfile
import tempfile
import urllib.request
import urllib.error
import uuid
from core import config
import re
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)


def detect_runner_arch(runner_name: str, runner_path: str | Path | None = None) -> str:
    """从 Runner 名称或目录结构解析架构，无法判断时返回空串。"""
    lowered = str(runner_name or "").lower()
    if "wow64" in lowered:
        return "WoW64"
    if "x86_64" in lowered or "amd64" in lowered:
        return "x86_64"
    if "arm64" in lowered or "aarch64" in lowered:
        return "arm64"
    if re.search(r"(^|[^a-z0-9])(i[3-6]86|x86)([^a-z0-9]|$)", lowered):
        return "x86"

    if runner_path:
        base = Path(runner_path)
        has_x64 = any(
            (base / rel).is_dir()
            for rel in (
                "lib/wine/x86_64-windows",
                "lib64/wine/x86_64-windows",
                "files/lib/wine/x86_64-windows",
                "files/lib64/wine/x86_64-windows",
            )
        )
        if has_x64:
            return "x86_64"
        has_x86 = any(
            (base / rel).is_dir()
            for rel in ("lib/wine/i386-windows", "files/lib/wine/i386-windows")
        )
        if has_x86:
            return "x86"
    return ""


def get_directory_size_dedup(
    path: str | Path,
    should_stop: Callable[[], bool] = lambda: False,
) -> int:
    """递归统计目录大小：硬链接按 (dev, ino) 去重，不跟随符号链接；取消返回 -1。"""
    root = Path(path)
    if not root.exists() or root.is_symlink():
        return 0
    try:
        st = os.lstat(root)
    except OSError:
        return 0
    if not root.is_dir():
        return st.st_size

    total = 0
    seen_inodes: set[tuple[int, int]] = set()
    stack = [root]
    while stack:
        if should_stop():
            return -1
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                            continue
                        est = entry.stat(follow_symlinks=False)
                        if est.st_nlink > 1:
                            inode_key = (est.st_dev, est.st_ino)
                            if inode_key in seen_inodes:
                                continue
                            seen_inodes.add(inode_key)
                        total += est.st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def parse_runner_version(display_name: str) -> tuple[int, ...]:
    """解析 Runner 名称中的数字版本号元组，供排序与降级检测复用。"""
    runner_name = str(display_name or "").split(" (", 1)[0]
    match = re.search(r"\d+(?:[._-]\d+)*", runner_name)
    return tuple(int(part) for part in re.split(r"[._-]", match.group())) if match else ()


class RunnerFetchError(RuntimeError):
    """获取 Runner 发布元数据失败。"""

    def __init__(self, kind: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


class RunnerDownloadCancelled(RuntimeError):
    """Runner 下载已被取消。"""


class RunnerManagerInterface:
    @abstractmethod
    def get_runner_all_releases(self, page=1, per_page=30): pass

    @abstractmethod
    def get_runner_download(self, release_data, progress_callback=None, cancel_event=None): pass

    @abstractmethod
    def get_release_info(self, release_data): pass

    @staticmethod
    def fetch_json(url, timeout=15):
        """Helper to fetch JSON data from a URL using urllib"""
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    if status in (403, 429):
                        raise RunnerFetchError(
                            "rate_limit",
                            f"GitHub API rate limit exceeded (HTTP {status}).",
                            status_code=status,
                        )
                    raise RunnerFetchError(
                        "http_error",
                        f"HTTP error {status} while fetching {url}.",
                        status_code=status,
                    )
                raw = response.read().decode("utf-8")
                return json.loads(raw)
        except RunnerFetchError:
            raise
        except urllib.error.HTTPError as e:
            status = e.code
            if status in (403, 429):
                logger.error("GitHub API rate limit exceeded (HTTP %s): %s", status, e)
                raise RunnerFetchError(
                    "rate_limit",
                    f"GitHub API rate limit exceeded (HTTP {status}).",
                    status_code=status,
                ) from e
            logger.error("HTTP error fetching %s: %s", url, e)
            raise RunnerFetchError(
                "http_error",
                f"HTTP error {status} while fetching {url}.",
                status_code=status,
            ) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            logger.error("Failed to connect to GitHub: %s", e)
            raise RunnerFetchError(
                "network_error",
                f"Network error while fetching {url}: {e}",
            ) from e
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error("Invalid JSON response from %s: %s", url, e)
            raise RunnerFetchError(
                "invalid_json",
                f"Invalid JSON response from {url}: {e}",
            ) from e

    @staticmethod
    def download_file(url, dest_path, progress_callback=None, cancel_event=None, timeout=30):
        """Helper to download a file with progress reporting and cancellation support"""
        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise RunnerDownloadCancelled("Download cancelled.")

            logger.info(f"Downloading: {url}...")
            with urllib.request.urlopen(url, timeout=timeout) as response:
                content_length = response.info().get("Content-Length") if response.info() else None
                try:
                    total_size = int(content_length) if content_length else 0
                except (TypeError, ValueError):
                    total_size = 0
                block_size = 8192
                downloaded = 0

                with open(dest_path, "wb") as f:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise RunnerDownloadCancelled("Download cancelled.")
                        buffer = response.read(block_size)
                        if not buffer:
                            break
                        downloaded += len(buffer)
                        f.write(buffer)

                        if progress_callback and total_size > 0:
                            percent = int(downloaded * 100 / total_size)
                            progress_callback(percent)

                if total_size > 0 and downloaded != total_size:
                    raise RuntimeError(
                        f"Incomplete download: expected {total_size} bytes, got {downloaded} bytes."
                    )

            return True
        except RunnerDownloadCancelled:
            logger.info("Download cancelled: %s", url)
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            raise
        except Exception as e:
            logger.error(f"Download failed: {e}", exc_info=True)
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            raise RuntimeError(f"Download failed: {e}") from e

    @staticmethod
    def extract_tar(tar_path, dest_dir, tag, compression="gz", cancel_event=None):
        """Handles extraction and cleanup for .tar.gz (gz) or .tar.xz (xz)"""
        logger.info("Extracting...")
        tar_path = Path(tar_path)
        dest_dir = Path(dest_dir)
        mode = f"r:{compression}"
        tmp_dir: Path | None = None
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise RunnerDownloadCancelled("Extraction cancelled.")

            dest_dir.mkdir(parents=True, exist_ok=True)
            # 在目标目录内创建隐藏临时目录，保证后续替换在同一文件系统内完成
            tmp_dir = Path(tempfile.mkdtemp(prefix=".extract-", dir=str(dest_dir)))

            with tarfile.open(tar_path, mode) as tar:
                members = tar.getmembers()
                if not members:
                    raise ValueError(f"Archive {tar_path.name} is empty.")
                root_folder = ""
                for member in members:
                    parts = [part for part in Path(member.name).parts if part not in ("", ".")]
                    if parts:
                        root_folder = parts[0]
                        break
                if not root_folder:
                    root_folder = f"runner-{tag}"

                def cancellable_filter(member, path):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RunnerDownloadCancelled("Extraction cancelled.")
                    return tarfile.tar_filter(member, path)

                tar.extractall(path=tmp_dir, filter=cancellable_filter)

            staged_dir = tmp_dir / root_folder
            if not staged_dir.is_dir() or not RunnerManagerInterface.is_runner_valid(staged_dir):
                raise ValueError(f"Extracted runner '{root_folder}' is invalid.")

            target_dir = dest_dir / root_folder
            if target_dir.exists():
                backup_dir = dest_dir / f".backup-{uuid.uuid4().hex}"
                os.replace(target_dir, backup_dir)
                try:
                    os.replace(staged_dir, target_dir)
                except Exception:
                    os.replace(backup_dir, target_dir)
                    raise
                shutil.rmtree(backup_dir, ignore_errors=True)
            else:
                os.replace(staged_dir, target_dir)

            logger.info(f"Success! Runner installed at: {target_dir}")
            if tar_path.exists():
                tar_path.unlink(missing_ok=True)
            return True
        except Exception as e:
            logger.error(f"Extraction failed: {e}", exc_info=True)
            if tar_path.exists():
                tar_path.unlink(missing_ok=True)
            return False
        finally:
            if tmp_dir is not None and tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
    
    @staticmethod
    def is_runner_valid(runner_path):
        """Checks if the runner path exists and is functional"""
        path = Path(runner_path)
        if not path.exists():
            return False
        
        # Check for standard Wine structure: /bin/wine
        wine_exe = path / "bin" / "wine"
        # Check for standard Proton structure: /files/bin/wine or the 'proton' script
        proton_exe = path / "files" / "bin" / "wine"
        proton_script = path / "proton"

        if wine_exe.exists() or proton_exe.exists() or proton_script.exists():
            return True

        logger.debug(f"{runner_path} is not a runner path.")
        return False
            
    @staticmethod
    def delete_runner(runner_dir, folder_name):
        """Deletes a runner folder from disk"""
        try:
            target = runner_dir / folder_name
            if target.exists() and target.is_dir():
                shutil.rmtree(target)
                logger.info(f"Runner {target} deleted sucessfully.")
                return True
            logger.warning(f"Runner {target} not found")
            return False
        except Exception as e:
            logger.error(f"Runner deletion failed: {e}", exc_info=True)
            raise RuntimeError(f"Prefix deletion failed: {e}")

    @staticmethod
    def get_all_installed_runners():
        """Returns a dict mapping 'Runner Name' to its full path"""
        user_settings = SettingsManager()
        runner_dirs = [
            Path(user_settings.get(config.USER_CONF_WINE_RUNNERS_PATH, config.WINE_RUNNERS_DIR)), 
            Path(user_settings.get(config.USER_CONF_PROTON_RUNNERS_PATH, config.PROTON_RUNNERS_DIR))
        ]

        runners = [
            (d.name, str(d))
            for base in runner_dirs
            if base.exists()
            for d in base.iterdir()
            if d.is_dir() and not d.name.startswith(".") and RunnerManagerInterface.is_runner_valid(d)
        ]
        runners.sort(key=RunnerManagerInterface._natural_sort_key, reverse=True)
        return dict(runners)
    
    @staticmethod
    def _natural_sort_key(item: tuple[str, str]) -> list:
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', item[0])]
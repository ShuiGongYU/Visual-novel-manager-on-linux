from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from core.prefix_runtime import is_prefix_running, prefix_busy

logger = logging.getLogger(__name__)

BACKUPS_DIR_NAME = ".backups"
BACKUP_TYPE_MANUAL = "manual"
BACKUP_TYPE_AUTO = "auto"


class PrefixBackupCancelled(RuntimeError):
    """容器备份/恢复/克隆操作已取消。"""


def format_size(num_bytes: int) -> str:
    """将字节数格式化为易读字符串。"""
    value = max(0, int(num_bytes or 0))
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(value)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{value} B"


def get_prefix_backups_dir(prefix_path: str | Path) -> Path:
    """返回指定容器对应的备份根目录：<prefixes_root>/.backups/<prefix_name>。"""
    path = Path(prefix_path)
    return path.parent / BACKUPS_DIR_NAME / path.name


def get_directory_size(path: str | Path) -> int:
    """使用 lstat 递归统计目录大小，绝不跟随符号链接。"""
    root = Path(path)
    if not root.exists() and not root.is_symlink():
        return 0
    try:
        st = os.lstat(root)
    except OSError:
        return 0
    if os.path.islink(root):
        return 0
    if not root.is_dir():
        return st.st_size

    total = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def check_free_space(target_dir: str | Path, required_bytes: int) -> None:
    """检查目标目录所在文件系统是否有足够剩余空间。"""
    target = Path(target_dir)
    probe = target
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free_bytes = shutil.disk_usage(probe).free
    if required_bytes > free_bytes:
        raise RuntimeError(
            f"Insufficient disk space: required {format_size(required_bytes)}, "
            f"available {format_size(free_bytes)}."
        )


def copy_tree_reflink(
    src: str | Path,
    dst: str | Path,
    cancel_event: Optional[threading.Event] = None,
) -> None:
    """使用 cp -a --reflink=auto 复制目录（保留符号链接不解引用），支持取消。"""
    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.exists():
        raise FileNotFoundError(f"Source directory not found: {src_path}")

    cp_bin = shutil.which("cp")
    if not cp_bin:
        raise RuntimeError("System command 'cp' is not available.")

    dst_path.mkdir(parents=True, exist_ok=True)
    cmd = [cp_bin, "-a", "--reflink=auto", f"{src_path}/.", str(dst_path)]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    try:
        while True:
            try:
                _, stderr = proc.communicate(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                pass
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
                raise PrefixBackupCancelled("Copy operation cancelled.")

        if proc.returncode != 0:
            detail = (stderr or "").strip() or f"exit code {proc.returncode}"
            raise RuntimeError(f"Failed to copy directory: {detail}")
    except Exception:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
        raise


def _read_backup_meta(backup_dir: Path) -> Optional[dict[str, Any]]:
    meta_path = backup_dir / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_backup_meta(backup_dir: Path, payload: dict[str, Any]) -> None:
    meta_path = backup_dir / "meta.json"
    fd, tmp_name = tempfile.mkstemp(prefix=".meta.", suffix=".tmp", dir=str(backup_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4)
            f.flush()
        os.replace(tmp_name, meta_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _validate_backup_id(backup_id: str) -> str:
    raw = str(backup_id or "").strip()
    if not raw or raw in (".", "..") or "/" in raw or "\\" in raw or raw.startswith("."):
        raise ValueError(f"Invalid backup id: {backup_id!r}")
    return raw


def _prune_auto_backups(backups_dir: Path, keep_id: str) -> None:
    """每个容器只保留最近一个 auto 备份，手动备份不清理。"""
    if not backups_dir.is_dir():
        return
    for entry in backups_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith(".") or entry.name == keep_id:
            continue
        meta = _read_backup_meta(entry)
        if meta and meta.get("type") == BACKUP_TYPE_AUTO:
            shutil.rmtree(entry, ignore_errors=True)


def _generate_backup_id(backups_dir: Path) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = stamp
    suffix = 1
    while (backups_dir / candidate).exists():
        candidate = f"{stamp}-{suffix}"
        suffix += 1
    return candidate


def _ensure_not_running(prefix_name: str, prefix_path: Path) -> None:
    if is_prefix_running(prefix_path):
        raise RuntimeError(f"Prefix '{prefix_name}' is currently running.")


def create_backup(
    prefix_name: str,
    prefix_path: str | Path,
    metadata: dict[str, Any],
    *,
    backup_type: str = BACKUP_TYPE_MANUAL,
    cancel_event: Optional[threading.Event] = None,
    acquire_lock: bool = True,
) -> Path:
    """创建容器备份；运行中拒绝，先写临时目录再原子改名。"""
    if backup_type not in (BACKUP_TYPE_MANUAL, BACKUP_TYPE_AUTO):
        raise ValueError(f"Unsupported backup type: {backup_type}")

    src_path = Path(prefix_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Prefix directory does not exist: {src_path}")

    _ensure_not_running(prefix_name, src_path)

    def _run() -> Path:
        _ensure_not_running(prefix_name, src_path)
        backups_dir = get_prefix_backups_dir(src_path)
        backups_dir.mkdir(parents=True, exist_ok=True)

        size_bytes = get_directory_size(src_path)
        check_free_space(backups_dir, size_bytes)

        backup_id = _generate_backup_id(backups_dir)
        tmp_dir = Path(tempfile.mkdtemp(prefix=f".tmp-{backup_id}-", dir=str(backups_dir)))
        final_dir = backups_dir / backup_id
        try:
            copy_tree_reflink(src_path, tmp_dir / "data", cancel_event=cancel_event)
            meta = {
                "id": backup_id,
                "name": prefix_name,
                "type": backup_type,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "size_bytes": size_bytes,
                "metadata": dict(metadata or {}),
            }
            _write_backup_meta(tmp_dir, meta)
            os.replace(tmp_dir, final_dir)
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

        if backup_type == BACKUP_TYPE_AUTO:
            _prune_auto_backups(backups_dir, keep_id=backup_id)
        return final_dir

    if acquire_lock:
        with prefix_busy(src_path, reason="backup"):
            return _run()
    return _run()


def list_backups(prefix_path: str | Path, *, include_size: bool = False) -> list[dict[str, Any]]:
    """列出指定容器的全部有效备份，按时间倒序排列。"""
    backups_dir = get_prefix_backups_dir(prefix_path)
    if not backups_dir.is_dir():
        return []

    items: list[dict[str, Any]] = []
    for entry in backups_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        meta = _read_backup_meta(entry)
        if meta is None:
            continue
        size_bytes = int(meta.get("size_bytes") or 0)
        if include_size and size_bytes <= 0:
            size_bytes = get_directory_size(entry / "data")
        items.append(
            {
                "id": entry.name,
                "name": str(meta.get("name") or ""),
                "type": str(meta.get("type") or BACKUP_TYPE_MANUAL),
                "created_at": str(meta.get("created_at") or ""),
                "size_bytes": size_bytes,
                "size_text": format_size(size_bytes) if include_size or size_bytes > 0 else "",
                "path": str(entry),
            }
        )
    items.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    return items


def delete_backup(prefix_path: str | Path, backup_id: str) -> None:
    """删除指定容器的单条备份。"""
    safe_id = _validate_backup_id(backup_id)
    target = get_prefix_backups_dir(prefix_path) / safe_id
    with prefix_busy(prefix_path, reason="delete_backup"):
        if not target.exists():
            raise FileNotFoundError(f"Backup not found: {safe_id}")
        shutil.rmtree(target)


def rename_prefix_backups(old_prefix_path: str | Path, new_name: str) -> tuple[Optional[Path], Optional[Path]]:
    """容器改名时同步重命名备份目录，返回 (old_dir, new_dir) 便于失败回滚。"""
    old_path = Path(old_prefix_path)
    old_dir = get_prefix_backups_dir(old_path)
    if not old_dir.exists():
        return (None, None)
    new_dir = old_path.parent / BACKUPS_DIR_NAME / new_name
    if new_dir.exists():
        raise FileExistsError(f"Backup directory already exists for '{new_name}': {new_dir}")
    new_dir.parent.mkdir(parents=True, exist_ok=True)
    os.replace(old_dir, new_dir)
    return (old_dir, new_dir)


def delete_prefix_backups(prefix_path: str | Path) -> None:
    """删除容器时一并清理其备份目录。"""
    backups_dir = get_prefix_backups_dir(prefix_path)
    if backups_dir.exists():
        shutil.rmtree(backups_dir)


def restore_backup(
    prefix_name: str,
    prefix_path: str | Path,
    backup_id: str,
    *,
    cancel_event: Optional[threading.Event] = None,
    update_metadata_fn: Optional[Callable[[dict[str, Any]], None]] = None,
    acquire_lock: bool = True,
) -> dict[str, Any]:
    """从备份恢复容器：先复制到同级临时目录再交换，任一步失败都完整还原。"""
    safe_id = _validate_backup_id(backup_id)
    target_path = Path(prefix_path)
    backups_dir = get_prefix_backups_dir(target_path)
    backup_dir = backups_dir / safe_id
    data_dir = backup_dir / "data"
    meta = _read_backup_meta(backup_dir)
    if meta is None or not data_dir.is_dir():
        raise FileNotFoundError(f"Backup '{safe_id}' is missing or corrupted.")

    _ensure_not_running(prefix_name, target_path)

    def _run() -> dict[str, Any]:
        _ensure_not_running(prefix_name, target_path)
        size_bytes = int(meta.get("size_bytes") or 0) or get_directory_size(data_dir)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        check_free_space(target_path.parent, size_bytes)

        token = uuid.uuid4().hex
        staged_dir = target_path.parent / f".restore-{target_path.name}-{token}"
        old_dir = target_path.parent / f".old-{target_path.name}-{token}"
        moved_old = False
        placed_new = False

        try:
            copy_tree_reflink(data_dir, staged_dir, cancel_event=cancel_event)

            if target_path.exists():
                os.replace(target_path, old_dir)
                moved_old = True

            os.replace(staged_dir, target_path)
            placed_new = True

            restored_meta = dict(meta.get("metadata") or {})
            restored_meta["name"] = prefix_name
            restored_meta["path"] = str(target_path)
            restored_meta["update_date"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if update_metadata_fn is not None:
                update_metadata_fn(restored_meta)
        except Exception:
            if placed_new and target_path.exists():
                try:
                    os.replace(target_path, staged_dir)
                except OSError as exc:
                    logger.error("恢复失败时移回新目录失败 (%s): %s", target_path, exc)
            if moved_old and old_dir.exists() and not target_path.exists():
                try:
                    os.replace(old_dir, target_path)
                except OSError as exc:
                    logger.error("恢复失败时还原旧目录失败 (%s): %s", old_dir, exc)
            if staged_dir.exists():
                shutil.rmtree(staged_dir, ignore_errors=True)
            raise

        if moved_old and old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)
        return restored_meta

    if acquire_lock:
        with prefix_busy(target_path, reason="restore"):
            return _run()
    return _run()


def clone_prefix(
    source_name: str,
    source_path: str | Path,
    target_name: str,
    source_metadata: dict[str, Any],
    *,
    cancel_event: Optional[threading.Event] = None,
    write_metadata_fn: Optional[Callable[[dict[str, Any]], None]] = None,
) -> Path:
    """克隆容器为独立副本并写入新元数据，不继承游戏关联。"""
    src_path = Path(source_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Source prefix directory does not exist: {src_path}")

    target_path = src_path.parent / target_name
    if target_path.exists():
        raise FileExistsError(f"Target prefix directory already exists: {target_path}")

    _ensure_not_running(source_name, src_path)

    with prefix_busy(src_path, reason="clone"):
        _ensure_not_running(source_name, src_path)
        size_bytes = get_directory_size(src_path)
        check_free_space(src_path.parent, size_bytes)

        staged_dir = src_path.parent / f".clone-{target_name}-{uuid.uuid4().hex}"
        placed = False
        try:
            copy_tree_reflink(src_path, staged_dir, cancel_event=cancel_event)
            os.replace(staged_dir, target_path)
            placed = True

            cloned_meta = dict(source_metadata or {})
            cloned_meta["name"] = target_name
            cloned_meta["path"] = str(target_path)
            cloned_meta["update_date"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if write_metadata_fn is not None:
                write_metadata_fn(cloned_meta)
        except Exception:
            if placed and target_path.exists():
                shutil.rmtree(target_path, ignore_errors=True)
            elif staged_dir.exists():
                shutil.rmtree(staged_dir, ignore_errors=True)
            raise
        return target_path

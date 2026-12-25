from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Optional

from core import config
from core.metadata.detail import GameDetail

logger = logging.getLogger(__name__)

# 严格限定为 uuid4().hex（32 位小写十六进制），避免路径穿越
_DETAIL_ID_RE = re.compile(r"^[0-9a-f]{32}$")

_TITLE_FIELDS = ("original_title", "cn_title", "en_title", "latin_title")


@lru_cache(maxsize=4096)
def _read_titles(path: Path, _mtime_ns: int, _size: int) -> dict[str, dict[str, str]]:
    """按文件版本缓存标题，避免列表刷新时反复解析完整资料。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("[DetailStore] 读取标题失败 '%s': %s", path.name, exc)
        return {}
    values = raw.get("source_values") if isinstance(raw, dict) else None
    if not isinstance(values, dict):
        return {}
    return {key: values[key] for key in _TITLE_FIELDS if isinstance(values.get(key), dict)}


class DetailStore:
    """按 detail_id 分文件持久化 GameDetail 的纯 Python 存储层。"""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self._base_dir = Path(base_dir) if base_dir is not None else None

    @property
    def base_dir(self) -> Path:
        return self._base_dir if self._base_dir is not None else config.DETAILS_DIR

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex

    @staticmethod
    def is_valid_id(detail_id: str) -> bool:
        return isinstance(detail_id, str) and bool(_DETAIL_ID_RE.fullmatch(detail_id))

    def _path_for(self, detail_id: str) -> Optional[Path]:
        if not self.is_valid_id(detail_id):
            return None
        return self.base_dir / f"{detail_id}.json"

    def exists(self, detail_id: str) -> bool:
        path = self._path_for(detail_id)
        return bool(path is not None and path.is_file())

    def load(self, detail_id: str) -> GameDetail:
        """读取指定 detail_id 的资料；ID 非法、文件缺失或损坏时返回空资料。"""
        path = self._path_for(detail_id)
        if path is None or not path.is_file():
            return GameDetail()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("[DetailStore] 读取损坏或异常文件 '%s' 失败: %s", detail_id, exc)
            return GameDetail()
        return GameDetail.from_dict(raw)

    def load_titles(self, detail_id: str) -> GameDetail:
        """仅读取各来源标题，供列表批量展示使用；返回值只读。"""
        path = self._path_for(detail_id)
        if path is None:
            return GameDetail()
        try:
            stat = path.stat()
        except OSError:
            return GameDetail()
        return GameDetail(source_values=_read_titles(path, stat.st_mtime_ns, stat.st_size))

    def save(self, detail_id: str, detail: GameDetail) -> str:
        """原子写入 GameDetail，若传入空 ID 则自动生成新 ID。"""
        target_id = detail_id if self.is_valid_id(detail_id) else ""
        if not target_id:
            if detail_id:
                raise ValueError(f"非法的 detail_id: {detail_id!r}")
            target_id = self.new_id()

        target_dir = self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"{target_id}.json"
        payload = json.dumps(detail.to_dict(), ensure_ascii=False, indent=2)

        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target_id}.",
            suffix=".tmp",
            dir=str(target_dir),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return target_id

    def delete(self, detail_id: str) -> bool:
        """删除指定 detail_id 的资料文件。"""
        path = self._path_for(detail_id)
        if path is None or not path.is_file():
            return False
        try:
            path.unlink()
            return True
        except OSError as exc:
            logger.warning("[DetailStore] 删除 '%s' 失败: %s", detail_id, exc)
            return False

    def copy(self, source_id: str) -> str:
        """将已有资料复制为新的 detail_id；源不存在或非法时返回空串。"""
        if not self.exists(source_id):
            return ""
        detail = self.load(source_id)
        return self.save(self.new_id(), detail)

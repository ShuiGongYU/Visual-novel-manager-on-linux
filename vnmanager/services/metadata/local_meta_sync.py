from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from core.game_manager import GameManager
from core.importing.local_meta import LocalMetaStore
from core.prefix_manager import PrefixManager
from services.game_metadata_service import GameMetadataService

logger = logging.getLogger(__name__)


def connect_local_meta_sync(
    game_name: str,
    prefix: str,
    root_dir: str,
    *,
    service: Optional[GameMetadataService] = None,
) -> None:
    """在元数据更新完成后一次性回写游戏目录下的 .vnmanager/meta.json。"""
    if not game_name or not root_dir:
        return
    target_root = Path(root_dir)
    if not target_root.is_dir():
        return

    meta_service = service if service is not None else GameMetadataService.get_instance()
    target_name = game_name
    target_prefix = prefix

    def _on_meta_updated(updated_name: str) -> None:
        if updated_name != target_name:
            return
        try:
            meta_service.metadata_updated.disconnect(_on_meta_updated)
        except (RuntimeError, TypeError):
            pass
        updated_card = GameManager.get_game(target_name)
        if updated_card is None or not target_root.is_dir():
            return
        prefix_info = PrefixManager.resolve_prefix_info(target_prefix) if target_prefix else None
        try:
            LocalMetaStore.save(target_root, updated_card, prefix_info=prefix_info)
        except Exception as exc:
            logger.warning("元数据更新后回写本地元数据失败 %s: %s", target_root, exc)

    try:
        meta_service.metadata_updated.connect(_on_meta_updated)
    except (AttributeError, RuntimeError, TypeError):
        pass

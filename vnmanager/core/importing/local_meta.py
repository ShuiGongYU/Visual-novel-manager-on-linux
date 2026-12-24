from __future__ import annotations

import json
import logging
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from core.metadata.user_overrides import (
    normalize_meta_field_sources,
    normalize_meta_locked_sources,
    normalize_meta_locks,
)
from core.model.game_card import GameCard, VALID_STATUSES, normalize_str_list

logger = logging.getLogger(__name__)


class LocalMetaStore:
    """管理游戏根目录下的 .vnmanager/meta.json 便携元数据（兼容读取 .lvnm/meta.json）。"""

    SCHEMA_VERSION = 1
    META_DIR_NAME = ".vnmanager"
    LEGACY_META_DIR_NAME = ".lvnm"
    META_DIR_NAMES = (META_DIR_NAME, LEGACY_META_DIR_NAME)
    META_FILE_NAME = "meta.json"

    @staticmethod
    def _is_within(base_dir: Path, target: Path) -> bool:
        try:
            target.resolve().relative_to(base_dir.resolve())
            return True
        except ValueError:
            return False

    @staticmethod
    def _resolve_safe_file(base_dir: Path, raw_path: Any, fallback_base: Optional[Path] = None) -> str:
        if not raw_path or not isinstance(raw_path, str):
            return ""
        text = raw_path.strip()
        if not text:
            return ""

        candidate_rel = Path(text)
        # 拒绝绝对路径和包含 .. 的路径穿越
        if candidate_rel.is_absolute() or ".." in candidate_rel.parts:
            logger.warning(f"拦截不安全的本地元数据路径: {raw_path}")
            return ""

        bases = [base_dir]
        if fallback_base is not None and fallback_base != base_dir:
            bases.append(fallback_base)

        for anchor in bases:
            anchor_resolved = anchor.resolve()
            resolved = (anchor_resolved / candidate_rel).resolve()
            if not LocalMetaStore._is_within(anchor_resolved, resolved):
                logger.warning(f"拦截越界本地元数据路径: {raw_path}")
                return ""
            if resolved.is_file():
                return str(resolved)
        return ""

    @staticmethod
    def _copy_asset(meta_dir: Path, src_path: str, asset_stem: str) -> str:
        if not src_path:
            return ""
        src = Path(src_path)
        if not src.is_file():
            return ""
        suffix = src.suffix.lower() or ".jpg"
        dest_name = f"{asset_stem}{suffix}"
        dest = meta_dir / dest_name
        try:
            if src.resolve() != dest.resolve():
                shutil.copy2(src, dest)
            return dest_name
        except OSError as e:
            logger.warning(f"复制本地元数据资源失败 {src} -> {dest}: {e}")
            return ""

    @staticmethod
    def _sanitize_prefix_info(prefix_info: dict[str, Any]) -> dict[str, Any]:
        sanitized = dict(prefix_info)
        sanitized["path"] = ""
        raw_runner = str(sanitized.get("runner", "") or "")
        if raw_runner:
            sanitized["runner"] = Path(raw_runner).name
        return sanitized

    @staticmethod
    def save(game_root: str | Path, card: GameCard, prefix_info: dict[str, Any] | None = None) -> Path:
        root = Path(game_root).resolve()
        meta_dir = root / LocalMetaStore.META_DIR_NAME
        meta_dir.mkdir(parents=True, exist_ok=True)

        exe_rel = ""
        if card.path:
            exe_path = Path(card.path)
            try:
                resolved_exe = exe_path.resolve() if exe_path.is_absolute() else (root / exe_path).resolve()
                exe_rel = resolved_exe.relative_to(root).as_posix()
            except ValueError:
                # 若可执行文件不在游戏根目录内，保留原始路径（加载时会做越界校验）
                exe_rel = str(card.path)

        cover_rel = LocalMetaStore._copy_asset(meta_dir, card.cover_path, "cover")
        layout_rel = LocalMetaStore._copy_asset(meta_dir, card.layout_path, "layout")

        # 便携元数据不导出本机 banner 锁；cover 锁仅导出标记，避免泄漏本机路径
        portable_locks = {
            k: v for k, v in card.meta_locks.items() if k not in ("cover", "banner")
        }
        cover_locked = "cover" in card.meta_locks

        payload: dict[str, Any] = {
            "schema_version": LocalMetaStore.SCHEMA_VERSION,
            "name": card.name,
            "path": exe_rel,
            "vndb": card.vndb,
            "bangumi": card.bangumi,
            "ymgal": card.ymgal,
            "ogtitle": card.ogtitle,
            "prefix": card.prefix,
            "cover_path": cover_rel,
            "layout_path": layout_rel,
            "cover_source_url": card.cover_source_url,
            "layout_source_url": card.layout_source_url,
            "envvar": dict(card.envvar),
            "dlloverride": dict(card.dlloverride),
            "gamescope": asdict(card.gamescope),
            "rtUpscaler": asdict(card.rtUpscaler),
            "pc98": asdict(card.pc98),
            "umu-gameid": card.umu_gameid,
            "umu-store": card.umu_store,
            "arguments": card.arguments,
            "pre_launch_args": card.pre_launch_args,
            "disable_network": bool(card.disable_network),
            "status": card.status if card.status in VALID_STATUSES else "not_started",
            "tags": list(card.tags),
            "developers": list(card.developers),
            "meta_locks": portable_locks,
            "meta_cover_locked": cover_locked,
            "meta_field_sources": dict(card.meta_field_sources),
            "meta_locked_sources": list(card.meta_locked_sources),
        }
        if isinstance(prefix_info, dict) and prefix_info:
            payload["prefix_info"] = LocalMetaStore._sanitize_prefix_info(prefix_info)

        meta_file = meta_dir / LocalMetaStore.META_FILE_NAME
        with open(meta_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=4, ensure_ascii=False)
        return meta_file

    @staticmethod
    def load(game_root: str | Path) -> Optional[dict[str, Any]]:
        root = Path(game_root)
        if not root.exists() or not root.is_dir():
            return None

        root_resolved = root.resolve()
        meta_dir: Optional[Path] = None
        meta_file: Optional[Path] = None
        for dir_name in LocalMetaStore.META_DIR_NAMES:
            candidate_dir = root_resolved / dir_name
            candidate_file = candidate_dir / LocalMetaStore.META_FILE_NAME
            if candidate_file.is_file():
                meta_dir = candidate_dir
                meta_file = candidate_file
                break
        if meta_dir is None or meta_file is None:
            return None

        try:
            with open(meta_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"读取本地元数据失败 {meta_file}: {e}")
            return None

        if not isinstance(raw, dict):
            logger.warning(f"本地元数据格式无效（预期 dict）: {meta_file}")
            return None

        resolved_exe = LocalMetaStore._resolve_safe_file(root_resolved, raw.get("path", ""))
        resolved_cover = LocalMetaStore._resolve_safe_file(
            meta_dir,
            raw.get("cover_path", ""),
            fallback_base=root_resolved,
        )
        resolved_layout = LocalMetaStore._resolve_safe_file(
            meta_dir,
            raw.get("layout_path", ""),
            fallback_base=root_resolved,
        )

        gamescope = raw.get("gamescope")
        rt_upscaler = raw.get("rtUpscaler")
        pc98 = raw.get("pc98")
        envvar = raw.get("envvar")
        dlloverride = raw.get("dlloverride")
        prefix_info = raw.get("prefix_info")

        raw_status = str(raw.get("status", "not_started") or "not_started").strip()
        status = raw_status if raw_status in VALID_STATUSES else "not_started"
        tags = normalize_str_list(raw.get("tags"))
        if not tags:
            legacy_label = str(raw.get("label", "") or "").strip()
            if legacy_label:
                tags = [legacy_label]
        developers = normalize_str_list(raw.get("developers"))

        raw_locks = raw.get("meta_locks")
        meta_locks = normalize_meta_locks(raw_locks)
        # 导入内容视为不可信，忽略外部自带的本机路径锁
        meta_locks.pop("banner", None)
        meta_locks.pop("cover", None)
        if raw.get("meta_cover_locked") is True and resolved_cover:
            meta_locks["cover"] = resolved_cover
        meta_field_sources = normalize_meta_field_sources(raw.get("meta_field_sources"))
        meta_locked_sources = normalize_meta_locked_sources(raw.get("meta_locked_sources"))

        normalized: dict[str, Any] = {
            "schema_version": int(raw.get("schema_version", LocalMetaStore.SCHEMA_VERSION)),
            "name": str(raw.get("name", "") or ""),
            "path": resolved_exe,
            "vndb": str(raw.get("vndb", "") or ""),
            "bangumi": str(raw.get("bangumi", "") or ""),
            "ymgal": str(raw.get("ymgal", "") or ""),
            "ogtitle": str(raw.get("ogtitle", "") or ""),
            "prefix": str(raw.get("prefix", "") or ""),
            "cover_path": resolved_cover,
            "layout_path": resolved_layout,
            "cover_source_url": str(raw.get("cover_source_url", "") or ""),
            "layout_source_url": str(raw.get("layout_source_url", "") or ""),
            "envvar": dict(envvar) if isinstance(envvar, dict) else {},
            "dlloverride": dict(dlloverride) if isinstance(dlloverride, dict) else {},
            "gamescope": dict(gamescope) if isinstance(gamescope, dict) else {"enabled": "false", "parameters": ""},
            "rtUpscaler": dict(rt_upscaler) if isinstance(rt_upscaler, dict) else {"enabled": "false", "parameters": ""},
            "pc98": dict(pc98) if isinstance(pc98, dict) else {},
            "umu-gameid": str(raw.get("umu-gameid", "umu-default") or "umu-default"),
            "umu-store": str(raw.get("umu-store", "none") or "none"),
            "arguments": str(raw.get("arguments", "") or ""),
            "pre_launch_args": str(raw.get("pre_launch_args", "") or ""),
            "disable_network": bool(raw.get("disable_network", False)),
            "status": status,
            "tags": tags,
            "developers": developers,
            "meta_locks": meta_locks,
            "meta_field_sources": meta_field_sources,
            "meta_locked_sources": meta_locked_sources,
        }
        if isinstance(prefix_info, dict) and prefix_info:
            normalized["prefix_info"] = dict(prefix_info)
        return normalized

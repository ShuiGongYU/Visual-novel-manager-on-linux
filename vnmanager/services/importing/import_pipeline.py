from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.importing.bundle_parser import ConfigBundleParser
from core.importing.local_meta import LocalMetaStore
from core.importing.models import ImportCandidate
from core.importing.scanners.base import normalize_path
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.settings_manager import SettingsManager
from services.game_metadata_service import GameMetadataService
from services.importing.asset_downloader import AssetDownloader
from services.importing.environment_executor import EnvironmentExecutor
from services.metadata.auto_match_service import AutoMatchService
from services.metadata.local_meta_sync import connect_local_meta_sync
from services.task_queue import TaskQueue

logger = logging.getLogger(__name__)

_VNDB_ID_RE = re.compile(r"^v\d+$")
_RISKY_GAME_FIELDS = (
    "pre_launch_script",
    "exit_script",
    "pre_launch_args",
    "registry_path",
)


class ImportConflictKind(StrEnum):
    """导入候选项与现有游戏库的冲突类别。"""

    NONE = "none"
    PATH_EXISTS = "path_exists"
    VNDB_EXISTS = "vndb_exists"
    NAME_ONLY = "name_only"


@dataclass(frozen=True)
class ConflictIndex:
    """预计算的游戏库冲突索引，避免对每个候选重复遍历与 resolve。"""

    exe_paths: dict[str, str]
    vndb_ids: dict[str, str]
    names: set[str]


@dataclass
class ImportOptions:
    """统一游戏入库行为选项。"""

    allow_risky_fields: bool = False
    auto_fetch_metadata: bool = True
    save_local_meta: bool = True
    force_without_vndb: bool = True


class GameImportPipeline:
    """统一游戏导入校验、冲突检测、原子落盘与任务队列编排管道。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameImportPipeline", text)

    @staticmethod
    def sanitize_game_data(game_data: dict[str, Any], allow_risky_fields: bool = False) -> dict[str, Any]:
        """按安全策略清洗游戏配置字典，默认剥离可执行脚本与注册表字段。"""
        cleaned = dict(game_data or {})
        if not allow_risky_fields:
            for field_name in _RISKY_GAME_FIELDS:
                cleaned.pop(field_name, None)
            cleaned["pre_launch_script_wait"] = False
        return cleaned

    @staticmethod
    def validate_candidate(
        candidate: ImportCandidate,
        allow_risky_fields: bool = False,
        force_without_vndb: bool = True,
    ) -> str:
        """校验候选项必填字段、可执行文件存在性、VNDB 格式与高风险字段。"""
        if candidate is None:
            return GameImportPipeline._tr("Import candidate is missing.")

        clean_name = str(candidate.clean_name or "").strip()
        if not clean_name:
            return GameImportPipeline._tr("Name is required.")

        exe_path = str(candidate.executable_path or "").strip()
        if not exe_path:
            return GameImportPipeline._tr("Executable path is required.")
        if not Path(exe_path).is_file():
            return GameImportPipeline._tr("Executable file does not exist: {path}").format(path=exe_path)

        raw_vndb = str(candidate.vndb_id or candidate.game_data.get("vndb") or "").strip()
        if raw_vndb and not _VNDB_ID_RE.fullmatch(raw_vndb):
            return GameImportPipeline._tr("Invalid VNDB ID '{vndb_id}'.").format(vndb_id=raw_vndb)
        if not force_without_vndb and not raw_vndb:
            return GameImportPipeline._tr("VNDB ID is required.")

        if not allow_risky_fields:
            warnings = list(candidate.risk_warnings or [])
            if not warnings:
                warnings = ConfigBundleParser.extract_risk_warnings(candidate.game_data)
            if warnings:
                return GameImportPipeline._tr(
                    "High-risk fields require confirmation: {warnings}"
                ).format(warnings="; ".join(warnings))

        return ""

    @classmethod
    def build_conflict_index(cls) -> ConflictIndex:
        """一次性读取现有游戏库并预计算标准化路径与 VNDB 索引。"""
        existing_games = GameManager.list_games()
        exe_paths: dict[str, str] = {}
        vndb_ids: dict[str, str] = {}
        names: set[str] = set()

        for existing_name, card in existing_games.items():
            names.add(existing_name)
            if card.path:
                norm_exe = normalize_path(card.path)
                if norm_exe:
                    exe_paths.setdefault(norm_exe, existing_name)
            vndb_val = str(card.vndb or "").strip().lower()
            if vndb_val:
                vndb_ids.setdefault(vndb_val, existing_name)

        return ConflictIndex(exe_paths=exe_paths, vndb_ids=vndb_ids, names=names)

    @classmethod
    def check_conflict(
        cls,
        candidate: ImportCandidate,
        index: Optional[ConflictIndex] = None,
    ) -> tuple[str, str]:
        """按路径 -> VNDB -> 名称三级优先级判定是否与现有库冲突。"""
        idx = index if index is not None else cls.build_conflict_index()

        candidate_exe = normalize_path(candidate.executable_path) if candidate.executable_path else ""
        if candidate_exe and candidate_exe in idx.exe_paths:
            return (ImportConflictKind.PATH_EXISTS, idx.exe_paths[candidate_exe])

        candidate_vndb = str(candidate.vndb_id or candidate.game_data.get("vndb") or "").strip().lower()
        if candidate_vndb and candidate_vndb in idx.vndb_ids:
            return (ImportConflictKind.VNDB_EXISTS, idx.vndb_ids[candidate_vndb])

        clean_name = str(candidate.clean_name or "").strip()
        if clean_name and clean_name in idx.names:
            return (ImportConflictKind.NAME_ONLY, clean_name)

        return (ImportConflictKind.NONE, "")

    @staticmethod
    def register_env_vars(envvar: dict[str, Any], runner_type: str = "") -> None:
        """把新增环境变量写入全局设置（仅应在游戏入库成功后调用）。"""
        if not isinstance(envvar, dict) or not envvar:
            return

        user_settings = SettingsManager()
        current_vars = list(user_settings.get(config.USER_CONF_ENV_VARIABLE_LIST, []))
        existing_keys = {var.get("key") for var in current_vars if isinstance(var, dict) and "key" in var}
        normalized_type = str(runner_type or "").strip().lower()
        has_new = False

        for key, value in envvar.items():
            if key in existing_keys:
                continue
            safe_id = str(key).lower().replace(" ", "_")
            entry: dict[str, Any] = {
                "id": safe_id,
                "name": key,
                "key": key,
                "value": value,
            }
            if normalized_type in ("wine", "proton"):
                entry["req"] = normalized_type
            current_vars.append(entry)
            existing_keys.add(key)
            has_new = True
            logger.info("已登记导入环境变量: %s", key)

        if has_new:
            user_settings.set(config.USER_CONF_ENV_VARIABLE_LIST, current_vars)

    @staticmethod
    def trigger_auto_metadata(card: GameCard, root_dir: str = "", save_local_meta: bool = True) -> None:
        """触发异步元数据补全（即使已有封面也抓取完整详情），并按需回写本地 meta.json。"""
        if not card.vndb and not card.bangumi and not card.ymgal:
            return

        service = GameMetadataService.get_instance()
        if save_local_meta and root_dir:
            connect_local_meta_sync(
                card.name,
                card.prefix,
                root_dir,
                service=service,
            )

        if card.vndb and not card.bangumi and not card.ymgal:
            service.fetch_vndb(card.name, card.vndb, card.cover_path)
            return

        source_ids: dict[str, str] = {}
        if card.vndb:
            source_ids["vndb"] = card.vndb
        if card.bangumi:
            source_ids["bangumi"] = card.bangumi
        if card.ymgal:
            source_ids["ymgal"] = card.ymgal
        service.fetch_metadata(card.name, source_ids=source_ids, current_cover_path=card.cover_path)

    @staticmethod
    def _download_candidate_assets(
        game_name: str,
        game_data: dict[str, Any],
        console_logger: Any = None,
    ) -> dict[str, Any]:
        updated = dict(game_data)
        for url_key, path_key, slot in (
            ("cover_source_url", "cover_path", "cover"),
            ("layout_source_url", "layout_path", "layout"),
        ):
            existing_path = str(updated.get(path_key, "") or "").strip()
            if existing_path and Path(existing_path).is_file():
                continue
            if existing_path and not Path(existing_path).is_file():
                updated[path_key] = ""

            source_url = str(updated.get(url_key, "") or "").strip()
            if not source_url:
                continue

            if console_logger:
                console_logger(f"Downloading game {slot} from URL...")
            downloaded = AssetDownloader.download_image(source_url, game_name, slot)
            if downloaded:
                updated[path_key] = downloaded
                if console_logger:
                    console_logger(f"Saved {slot} to: {Path(downloaded).name}")
            elif console_logger:
                console_logger(f"[WARNING] Failed to download {slot} from {source_url}, skipping...")
        return updated

    @classmethod
    def register_game_atomic(
        cls,
        candidate: ImportCandidate,
        options: Optional[ImportOptions] = None,
    ) -> GameCard:
        """原子组装完整 GameCard 并一次性写入库，仅在成功后登记环境变量与本地元数据。"""
        opts = options or ImportOptions()
        clean_name = str(candidate.clean_name or "").strip()
        exe_path = str(candidate.executable_path or "").strip()
        if not clean_name:
            raise ValueError("Game name is required.")
        if not exe_path or not Path(exe_path).is_file():
            raise ValueError(f"Executable file does not exist: {exe_path}")

        raw_vndb = str(candidate.vndb_id or candidate.game_data.get("vndb") or "").strip()
        if raw_vndb and not _VNDB_ID_RE.fullmatch(raw_vndb):
            raise ValueError(f"Invalid VNDB ID '{raw_vndb}'.")
        if not opts.force_without_vndb and not raw_vndb:
            raise ValueError("VNDB ID is required.")

        games_dict = GameManager._load_data()
        if clean_name in games_dict:
            raise ValueError(f"A game named '{clean_name}' already exists in the library.")

        sanitized = cls.sanitize_game_data(candidate.game_data, allow_risky_fields=opts.allow_risky_fields)
        prepared = cls._download_candidate_assets(clean_name, sanitized)

        prefix_name = ""
        if candidate.environment and candidate.environment.prefix_name:
            prefix_name = str(candidate.environment.prefix_name).strip()
        else:
            prefix_name = str(prepared.get("prefix", "") or "").strip()

        prepared["path"] = exe_path
        prepared["prefix"] = prefix_name
        prepared["vndb"] = raw_vndb or str(prepared.get("vndb", "") or "")

        card = GameCard.from_dict(clean_name, prepared)
        card.update_date = datetime.today().strftime("%Y-%m-%d %H:%M:%S")

        savedata_settings = SettingsManager().get(config.USER_CONF_SAVEDATA, {})
        if isinstance(savedata_settings, dict) and (
            savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False)
            and savedata_settings.get(config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES, False)
        ):
            card.gdrive = True

        # 一次性写入完整卡片，避免 add_game + update_game 两次落盘产生半成品窗口
        games_dict[clean_name] = card.to_dict()
        GameManager._save_data(games_dict)
        logger.info("游戏 '%s' 已原子入库", clean_name)

        runner_type = ""
        if candidate.environment and candidate.environment.runner_type:
            runner_type = str(candidate.environment.runner_type)
        elif card.prefix:
            resolved_pfx = PrefixManager.resolve_prefix_info(card.prefix)
            if isinstance(resolved_pfx, dict):
                runner_type = str(resolved_pfx.get("type", "") or "")
        cls.register_env_vars(card.envvar, runner_type=runner_type)

        if opts.save_local_meta and candidate.root_dir:
            root_path = Path(candidate.root_dir)
            if root_path.is_dir():
                prefix_info = PrefixManager.resolve_prefix_info(card.prefix) if card.prefix else None
                try:
                    LocalMetaStore.save(root_path, card, prefix_info=prefix_info)
                except Exception as exc:
                    logger.warning("写入本地元数据失败 %s: %s", root_path, exc)

        if opts.auto_fetch_metadata:
            if card.vndb or card.bangumi or card.ymgal:
                cls.trigger_auto_metadata(card, candidate.root_dir, save_local_meta=opts.save_local_meta)
            need_match, _ = AutoMatchService.plan_metadata_completion(card)
            if need_match:
                AutoMatchService.get_instance().enqueue_cards(
                    [(card, candidate.root_dir)],
                    save_local_meta=opts.save_local_meta,
                )
            AutoMatchService.get_instance().request_record_pull([card.name])

        return card

    @classmethod
    def enqueue_import(
        cls,
        queue: TaskQueue,
        candidate: ImportCandidate,
        options: ImportOptions | None = None,
    ) -> str:
        """校验候选项与冲突后，将环境准备、封面下载与原子入库排入 TaskQueue。"""
        opts = options or ImportOptions()

        err = cls.validate_candidate(
            candidate,
            allow_risky_fields=opts.allow_risky_fields,
            force_without_vndb=opts.force_without_vndb,
        )
        if err:
            return err

        conflict_kind, existing_name = cls.check_conflict(candidate)
        if conflict_kind == ImportConflictKind.PATH_EXISTS:
            return GameImportPipeline._tr("Executable path already exists in library as '{name}'.").format(
                name=existing_name
            )
        if conflict_kind == ImportConflictKind.VNDB_EXISTS:
            return GameImportPipeline._tr("VNDB entry already exists in library as '{name}'.").format(
                name=existing_name
            )
        if conflict_kind == ImportConflictKind.NAME_ONLY:
            return GameImportPipeline._tr("A game named '{name}' already exists in the library.").format(
                name=existing_name
            )

        if candidate.environment is not None:
            env_err = EnvironmentExecutor.enqueue(queue, candidate.environment)
            if env_err:
                return env_err

        staged_candidate = replace(
            candidate,
            game_data=cls.sanitize_game_data(candidate.game_data, allow_risky_fields=opts.allow_risky_fields),
        )
        registered_holder: list[GameCard] = []

        def _task_download_assets(logger, cancel_event: Optional[threading.Event] = None) -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Artwork download cancelled.")
            staged_candidate.game_data = cls._download_candidate_assets(
                staged_candidate.clean_name,
                staged_candidate.game_data,
                console_logger=logger,
            )

        def _task_register(logger, cancel_event: Optional[threading.Event] = None) -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Game registration cancelled.")
            logger(f"Registering game '{staged_candidate.clean_name}'...")
            # 后台线程内延后自动元数据拉取到主线程回调，防止 QObject 线程亲和性错乱
            worker_opts = replace(opts, auto_fetch_metadata=False)
            card = cls.register_game_atomic(staged_candidate, worker_opts)
            registered_holder.append(card)
            logger(f"Game '{card.name}' registered successfully.")

        def _on_registered() -> None:
            if opts.auto_fetch_metadata and registered_holder:
                card = registered_holder[0]
                if card.vndb or card.bangumi or card.ymgal:
                    cls.trigger_auto_metadata(
                        card,
                        staged_candidate.root_dir,
                        save_local_meta=opts.save_local_meta,
                    )
                need_match, _ = AutoMatchService.plan_metadata_completion(card)
                if need_match:
                    AutoMatchService.get_instance().enqueue_cards(
                        [(card, staged_candidate.root_dir)],
                        save_local_meta=opts.save_local_meta,
                    )
                AutoMatchService.get_instance().request_record_pull([card.name])

        queue.add_task(
            _task_download_assets,
            {},
            GameImportPipeline._tr("Downloading game artwork"),
        )
        queue.add_task(
            _task_register,
            {},
            GameImportPipeline._tr("Registering game: {name}").format(name=staged_candidate.clean_name),
            on_finished_callback=_on_registered,
        )
        return ""

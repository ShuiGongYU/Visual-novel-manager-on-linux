from collections import deque
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any, Iterable, Optional

from PySide6.QtCore import QLocale, QObject, Signal

from core import config
from core.game_manager import GameManager
from core.metadata.detail import GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.id_parser import parse_source_id
from core.metadata.merger import (
    SUPPORTED_SOURCES,
    effective_field_priorities,
    strip_sources_from_detail,
)
from core.metadata.models import MetadataRecord
from core.metadata.rate_limiter import SlidingWindowRateLimiter, get_vndb_rate_limiter
from core.metadata.user_overrides import (
    is_manual_name,
    normalize_lock_value,
    normalize_meta_field_sources,
    normalize_meta_locked_sources,
    resolve_display_title,
    resolve_effective_developers,
    resolve_effective_original_title,
)
from core.settings_manager import SettingsManager
from core.steamgrid_manager import SteamGridDbManager
from services.metadata.workers import MetadataAggregateWorker
from services.settings_service import SettingsService
from services.workers.steamgrid_workers import SteamGridDbCoverWorker

logger = logging.getLogger(__name__)

MAX_CONCURRENT_BATCH_FETCHES = 2


@dataclass
class _FetchRequest:
    name: str
    merged_ids: dict[str, str]
    enabled: list[str]
    priorities: Any
    timeout_sec: int
    current_cover_path: str
    language: str
    skip_similarity_filter: bool
    existing_detail: Optional[GameDetail]
    high_priority: bool = False
    replace_cover: bool = False
    search_title: str = ""
    locked_sources: tuple[str, ...] = ()
    excluded_ids: Optional[dict[str, str]] = None
    cover_locked: bool = False
    banner_locked: bool = False
    auto_match_missing: bool = False
    preferred_cover_source: str = ""
    preferred_cover_only: bool = False


class GameMetadataService(QObject):
    """封装多数据源聚合与 SteamGridDB 封面后台拉取的单例服务。"""

    _instance: Optional["GameMetadataService"] = None

    metadata_updated = Signal(str)
    metadata_failed = Signal(str, str)
    fetch_state_changed = Signal(str, bool)
    sources_unmatched = Signal(str, list)

    @classmethod
    def get_instance(cls) -> "GameMetadataService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(
        self,
        parent: Optional[QObject] = None,
        *,
        detail_store: Optional[DetailStore] = None,
        rate_limiter: Optional[SlidingWindowRateLimiter] = None,
        max_concurrent_batch: int = MAX_CONCURRENT_BATCH_FETCHES,
    ) -> None:
        super().__init__(parent)
        self._meta_workers: dict[str, Any] = {}
        self._batch_active: set[str] = set()
        self._pending_batch: deque[_FetchRequest] = deque()
        self._pending_batch_names: set[str] = set()
        self._sgdb_workers: dict[str, Any] = {}
        self._retired_workers: set[Any] = set()
        self._detail_store = detail_store or DetailStore()
        self._rate_limiter = rate_limiter or get_vndb_rate_limiter()
        self._max_concurrent_batch = max(1, int(max_concurrent_batch))

    def _retire_worker(self, prev: Any) -> None:
        if prev is None:
            return
        if hasattr(prev, "cancel"):
            prev.cancel()
        self._retired_workers.add(prev)

    def _release_worker(self, worker: Any) -> None:
        self._retired_workers.discard(worker)

    def is_fetching(self, name: str) -> bool:
        """查询指定游戏是否正在抓取或排队等待抓取。"""
        return name in self._meta_workers or name in self._pending_batch_names

    def has_pending_fetches(self) -> bool:
        """查询是否仍有活跃或排队的元数据抓取任务。"""
        return bool(self._meta_workers or self._pending_batch)

    def cancel_all(self, *, batch_only: bool = False) -> None:
        """清空等待队列并中断正在运行的抓取线程（含等待限速器的线程）。"""
        queued = list(self._pending_batch_names)
        self._pending_batch.clear()
        self._pending_batch_names.clear()
        for name in queued:
            if name not in self._meta_workers:
                self.fetch_state_changed.emit(name, False)

        targets = list(self._batch_active) if batch_only else list(self._meta_workers.keys())
        for name in targets:
            worker = self._meta_workers.pop(name, None)
            self._batch_active.discard(name)
            if worker is not None:
                self._retire_worker(worker)
                self.fetch_state_changed.emit(name, False)

    @staticmethod
    def _resolve_language(settings: SettingsManager) -> str:
        raw_lang = str(settings.get(config.USER_CONF_LANGUAGE, "") or "").strip()
        if raw_lang:
            return raw_lang
        # 界面语言为空表示跟随系统，与 LanguageManager.apply 使用相同的 QLocale()
        return QLocale().name()

    @staticmethod
    def read_title_display_context(
        settings: Optional[SettingsManager] = None,
    ) -> tuple[str, str, list[str]]:
        """一次性读取 (title_language, app_language, name_order)，避免逐游戏重复读设置。"""
        cfg = settings if settings is not None else SettingsManager()
        title_lang = str(
            SettingsService.read(
                cfg,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TITLE_LANGUAGE}",
            )
            or config.DEFAULT_TITLE_LANGUAGE
        )
        app_lang = GameMetadataService._resolve_language(cfg)
        priorities = SettingsService.read(
            cfg,
            f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_FIELD_PRIORITIES}",
        )
        name_order = effective_field_priorities(app_lang, priorities)["name"]
        return title_lang, app_lang, name_order

    @staticmethod
    def resolve_card_display_title(
        card: Any,
        *,
        context: tuple[str, str, list[str]],
        detail_store: Optional[DetailStore] = None,
        detail: Optional[GameDetail] = None,
    ) -> str:
        """按已读取的标题显示上下文解析卡片标题；手动命名跳过详情读取。"""
        if is_manual_name(card):
            return str(card.name or "")
        title_lang, app_lang, name_order = context
        loaded_detail = detail
        if loaded_detail is None:
            if card.detail_id:
                store = detail_store or DetailStore()
                loaded_detail = store.load(card.detail_id)
            else:
                loaded_detail = GameDetail()
        return resolve_display_title(
            card,
            loaded_detail,
            title_language=title_lang,
            app_language=app_lang,
            name_order=name_order,
        )

    @staticmethod
    def _read_metadata_options() -> tuple[list[str], dict[str, list[str]], int, str]:
        settings = SettingsManager()
        enabled: list[str] = []
        source_keys = {
            "vndb": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_VNDB_ENABLED}",
            "bangumi": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_ENABLED}",
            "ymgal": f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_YMGAL_ENABLED}",
        }
        for src in SUPPORTED_SOURCES:
            if SettingsService.read(settings, source_keys[src]):
                enabled.append(src)

        priorities = SettingsService.read(
            settings,
            f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_FIELD_PRIORITIES}",
        )
        timeout_sec = int(
            SettingsService.read(
                settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TIMEOUT}",
            )
        )
        language = GameMetadataService._resolve_language(settings)
        return enabled, priorities, timeout_sec, language

    def _spawn_worker(self, req: _FetchRequest) -> None:
        already_active = req.name in self._meta_workers
        prev = self._meta_workers.pop(req.name, None)
        self._batch_active.discard(req.name)
        self._retire_worker(prev)

        worker = MetadataAggregateWorker(
            req.name,
            source_ids=req.merged_ids,
            enabled_sources=req.enabled,
            field_priorities=req.priorities,
            timeout_seconds=req.timeout_sec,
            current_cover_path=req.current_cover_path,
            skip_similarity_filter=req.skip_similarity_filter,
            existing_detail=req.existing_detail,
            language=req.language,
            rate_limiter=self._rate_limiter,
            search_title=req.search_title,
            locked_sources=req.locked_sources,
            excluded_ids=req.excluded_ids,
            cover_locked=req.cover_locked,
            banner_locked=req.banner_locked,
            auto_match_missing=req.auto_match_missing,
            preferred_cover_source=req.preferred_cover_source,
            preferred_cover_only=req.preferred_cover_only,
            replace_cover=req.replace_cover,
        )
        self._meta_workers[req.name] = worker
        if not req.high_priority:
            self._batch_active.add(req.name)
        if not already_active:
            self.fetch_state_changed.emit(req.name, True)
        worker.finished.connect(
            lambda gname, payload, w=worker, replace=req.replace_cover: self._on_metadata_finished(
                w, gname, payload, replace_cover=replace
            )
        )
        worker.start()

    def _enqueue_or_start(self, req: _FetchRequest) -> None:
        # 详情页等用户主动请求优先立即执行，不受批量并发上限阻塞
        if req.high_priority:
            if req.name in self._pending_batch_names:
                self._pending_batch = deque(r for r in self._pending_batch if r.name != req.name)
                self._pending_batch_names.discard(req.name)
            self._spawn_worker(req)
            return

        if req.name in self._meta_workers or req.name in self._pending_batch_names:
            return
        if len(self._batch_active) < self._max_concurrent_batch:
            self._spawn_worker(req)
        else:
            self._pending_batch.append(req)
            self._pending_batch_names.add(req.name)
            self.fetch_state_changed.emit(req.name, True)

    def _pump_batch(self) -> None:
        while len(self._batch_active) < self._max_concurrent_batch and self._pending_batch:
            req = self._pending_batch.popleft()
            self._pending_batch_names.discard(req.name)
            if req.name in self._meta_workers:
                continue
            self._spawn_worker(req)

    def fetch_metadata(
        self,
        name: str,
        source_ids: Optional[dict[str, str]] = None,
        current_cover_path: str = "",
        *,
        skip_similarity_filter: bool = False,
        high_priority: bool = True,
        only_source: str = "",
    ) -> None:
        """异步并发拉取启用源元数据并按字段优先级写回游戏记录与详情文件。

        only_source 指定时严格限定为单一来源（不合并其他来源、不查月幕）。
        """
        if not name and not any((source_ids or {}).values()):
            return

        restricted = str(only_source or "").strip().lower()
        if restricted and restricted not in SUPPORTED_SOURCES:
            self.metadata_failed.emit(name, "no_enabled_source")
            return

        enabled, priorities, timeout_sec, language = self._read_metadata_options()
        merged_ids = dict(source_ids or {})
        card = GameManager.get_game(name) if name else None
        existing_detail: Optional[GameDetail] = None
        locked_sources: tuple[str, ...] = ()
        cover_locked = False
        banner_locked = False
        preferred_cover_source = ""
        if card is not None:
            if not current_cover_path and card.cover_path:
                current_cover_path = card.cover_path
            if card.detail_id:
                existing_detail = self._detail_store.load(card.detail_id)
            locked_sources = tuple(card.meta_locked_sources)
            cover_locked = "cover" in card.meta_locks
            banner_locked = "banner" in card.meta_locks
            preferred_cover_source = card.meta_field_sources.get("cover", "")
            for src in SUPPORTED_SOURCES:
                if not merged_ids.get(src):
                    merged_ids[src] = str(getattr(card, src, "") or "")

        # vndb 字段可能存的是 SteamGridDB ID，不能拿去查 VNDB
        merged_ids = {src: parse_source_id(src, merged_ids.get(src, "")) for src in SUPPORTED_SOURCES}

        if restricted:
            merged_ids = {restricted: merged_ids.get(restricted, "")}
            if restricted in locked_sources and not merged_ids.get(restricted):
                enabled = []
            elif merged_ids.get(restricted) or restricted in enabled:
                enabled = [restricted]
            else:
                enabled = []
            if preferred_cover_source and preferred_cover_source != restricted:
                preferred_cover_source = ""
        else:
            # 已锁定且为空的来源视为“不关联”，不参与本次抓取/搜索
            enabled = [src for src in enabled if not (src in locked_sources and not merged_ids.get(src))]

            # 若显式指定了某个源 ID 而该源当前未开启，仍允许本次按 ID 拉取
            for src, sid in merged_ids.items():
                if sid and src in SUPPORTED_SOURCES and src not in enabled:
                    enabled.append(src)

        if not enabled:
            self.metadata_failed.emit(name, "no_enabled_source")
            return

        req = _FetchRequest(
            name=name,
            merged_ids=merged_ids,
            enabled=enabled,
            priorities=priorities,
            timeout_sec=timeout_sec,
            current_cover_path=current_cover_path,
            language=language,
            skip_similarity_filter=skip_similarity_filter,
            existing_detail=existing_detail,
            high_priority=high_priority,
            locked_sources=locked_sources,
            cover_locked=cover_locked,
            banner_locked=banner_locked,
            preferred_cover_source=preferred_cover_source,
        )
        self._enqueue_or_start(req)

    def enqueue_batch_fetch(
        self,
        name: str,
        source_ids: Optional[dict[str, str]] = None,
        current_cover_path: str = "",
        *,
        only_source: str = "",
    ) -> None:
        """以批量低优先级有界并发队列触发元数据抓取。"""
        self.fetch_metadata(
            name,
            source_ids=source_ids,
            current_cover_path=current_cover_path,
            high_priority=False,
            only_source=only_source,
        )

    def apply_match(
        self,
        name: str,
        *,
        source_ids: Optional[dict[str, str]] = None,
        search_title: str = "",
        replace_cover: bool = False,
        locks: Optional[dict[str, Any]] = None,
        field_sources: Optional[dict[str, str]] = None,
        locked_sources: Optional[Iterable[str]] = None,
        fetch: bool = True,
    ) -> bool:
        """一次性提交来源 ID、字段锁、字段来源与来源锁并按需后台抓取与补全。"""
        if not name:
            return False
        card = GameManager.get_game(name)
        if card is None:
            return False

        submitted_ids = source_ids if isinstance(source_ids, dict) else {}
        cleaned_ids: dict[str, str] = {}
        id_updates: dict[str, str] = {}
        changed_or_cleared: set[str] = set()
        excluded_ids: dict[str, str] = {}
        unsubmitted_sgdb_vndb = False

        for src in SUPPORTED_SOURCES:
            existing = str(getattr(card, src, "") or "").strip()
            if src not in submitted_ids:
                parsed_existing = parse_source_id(src, existing)
                if parsed_existing:
                    cleaned_ids[src] = parsed_existing
                elif src == "vndb" and existing.lower().startswith("sgdb"):
                    unsubmitted_sgdb_vndb = True
                continue

            raw_val = str(submitted_ids.get(src) or "").strip()
            if not raw_val:
                id_updates[src] = ""
                cleaned_ids[src] = ""
                if existing:
                    changed_or_cleared.add(src)
                    parsed_old = parse_source_id(src, existing)
                    if parsed_old:
                        excluded_ids[src] = parsed_old
                continue

            parsed = parse_source_id(src, raw_val)
            if not parsed:
                logger.warning("[Metadata] 游戏 '%s' 源 '%s' 输入无效: %r", name, src, raw_val)
                self.metadata_failed.emit(name, f"invalid_id:{src}")
                return False

            id_updates[src] = parsed
            cleaned_ids[src] = parsed
            if parsed != existing:
                changed_or_cleared.add(src)

        next_locks = dict(card.meta_locks)
        if locks is not None:
            if not isinstance(locks, dict):
                self.metadata_failed.emit(name, "invalid_lock:locks")
                return False
            validated_locks: dict[str, Any] = {}
            for field_name, val in locks.items():
                ok, normalized = normalize_lock_value(str(field_name or "").strip(), val)
                if not ok:
                    self.metadata_failed.emit(name, f"invalid_lock:{field_name}")
                    return False
                validated_locks[str(field_name).strip()] = normalized
            next_locks = validated_locks

        next_field_sources = (
            normalize_meta_field_sources(field_sources)
            if field_sources is not None
            else dict(card.meta_field_sources)
        )
        next_locked_sources = (
            normalize_meta_locked_sources(locked_sources)
            if locked_sources is not None
            else list(card.meta_locked_sources)
        )

        cover_locked = "cover" in next_locks
        banner_locked = "banner" in next_locks
        preferred_cover_source = next_field_sources.get("cover", "")
        effective_replace_cover = bool(replace_cover and not cover_locked)

        updates: dict[str, Any] = dict(id_updates)
        updates["meta_locks"] = next_locks
        updates["meta_field_sources"] = next_field_sources
        updates["meta_locked_sources"] = next_locked_sources

        # 在单次 update_game 落盘前同步计算本地生效值
        preview_card = GameManager.get_game(name) or card
        for key, value in updates.items():
            setattr(preview_card, key, value)
        preview_detail = self._detail_store.load(card.detail_id) if card.detail_id else GameDetail()
        if changed_or_cleared:
            old_banner = preview_detail.banner
            preview_detail = strip_sources_from_detail(preview_detail, changed_or_cleared)
            if banner_locked and old_banner.local_path:
                preview_detail.banner = old_banner

        enabled_cfg, priorities, timeout_sec, language = self._read_metadata_options()
        orders = effective_field_priorities(language, priorities)
        eff_og = resolve_effective_original_title(preview_card, preview_detail, orders["name"])
        eff_devs = resolve_effective_developers(preview_card, preview_detail, orders["developers"])
        if "original_title" in next_locks or eff_og:
            updates["ogtitle"] = eff_og
        if "developers" in next_locks or eff_devs:
            updates["developers"] = eff_devs
        if cover_locked and next_locks.get("cover"):
            updates["cover_path"] = str(next_locks["cover"])

        GameManager.update_game(name, updates)
        card = GameManager.get_game(name) or card

        if changed_or_cleared and card.detail_id:
            self.discard_source_detail(name, changed_or_cleared, preserve_banner=banner_locked)

        if not fetch:
            self.metadata_updated.emit(name)
            return True

        active_sources: list[str] = []
        for src in SUPPORTED_SOURCES:
            if cleaned_ids.get(src):
                active_sources.append(src)
            elif (
                src in enabled_cfg
                and src not in next_locked_sources
                and not (src == "vndb" and unsubmitted_sgdb_vndb)
            ):
                active_sources.append(src)

        if not active_sources:
            # 全部来源均清空且未开启可自动匹配源时，仅清理无锁详情文件
            if card.detail_id and not any(cleaned_ids.values()):
                old_id = card.detail_id
                GameManager.update_game(name, {"detail_id": ""})
                GameManager.cleanup_detail_and_banner(old_id, store=self._detail_store)
            self.metadata_updated.emit(name)
            return True

        existing_detail = self._detail_store.load(card.detail_id) if card.detail_id else None
        # 仅指定封面来源时不回退到其他来源，下载失败保留原封面
        preferred_cover_only = bool(preferred_cover_source) and not cover_locked and not effective_replace_cover
        force_cover_download = effective_replace_cover or preferred_cover_only
        cover_path = "" if force_cover_download else card.cover_path

        req = _FetchRequest(
            name=name,
            merged_ids=cleaned_ids,
            enabled=active_sources,
            priorities=priorities,
            timeout_sec=timeout_sec,
            current_cover_path=cover_path,
            language=language,
            skip_similarity_filter=True,
            existing_detail=existing_detail,
            high_priority=True,
            replace_cover=force_cover_download,
            search_title=str(search_title or "").strip(),
            locked_sources=tuple(next_locked_sources),
            excluded_ids=excluded_ids or None,
            cover_locked=cover_locked,
            banner_locked=banner_locked,
            auto_match_missing=True,
            preferred_cover_source=preferred_cover_source,
            preferred_cover_only=preferred_cover_only,
        )
        self._enqueue_or_start(req)
        # 本地改动已生效，不等联网结果
        self.metadata_updated.emit(name)
        return True

    def rematch_metadata(
        self,
        name: str,
        source_ids: dict[str, str],
        current_cover_path: str = "",
        *,
        replace_cover: bool = False,
    ) -> bool:
        """兼容入口：转发到 apply_match。"""
        _ = current_cover_path
        return self.apply_match(
            name,
            source_ids=source_ids,
            replace_cover=replace_cover,
            fetch=True,
        )

    def discard_source_detail(
        self,
        name: str,
        sources: Iterable[str],
        *,
        preserve_banner: Optional[bool] = None,
    ) -> None:
        """源 ID 变更后移除该源的旧资料及不再使用的横幅，避免残留其他作品的内容。"""
        changed = set(sources)
        card = GameManager.get_game(name)
        if not changed or card is None or not self._detail_store.exists(card.detail_id):
            return
        keep_banner = ("banner" in card.meta_locks) if preserve_banner is None else bool(preserve_banner)
        old_detail = self._detail_store.load(card.detail_id)
        stripped = strip_sources_from_detail(old_detail, changed)
        if keep_banner and old_detail.banner.local_path:
            stripped.banner = old_detail.banner
        self._detail_store.save(card.detail_id, stripped)
        old_banner = old_detail.banner.local_path
        if old_banner and old_banner != stripped.banner.local_path and not keep_banner:
            GameManager.cleanup_banner(old_banner, store=self._detail_store)

    def fetch_vndb(self, name: str, vndb_id: str, current_cover_path: str = "") -> None:
        """兼容旧接口：以指定 VNDB ID 触发聚合元数据拉取。"""
        if not name or not vndb_id:
            return
        self.fetch_metadata(
            name,
            source_ids={"vndb": vndb_id},
            current_cover_path=current_cover_path,
            high_priority=True,
        )

    def fetch_sgdb_cover(self, name: str, sgdb_id: int) -> bool:
        """异步拉取 SteamGridDB 主竖版封面；未配置 API key 时直接返回 False。"""
        api_key = SteamGridDbManager._get_api_key()
        if not api_key:
            return False

        prev = self._sgdb_workers.pop(name, None)
        self._retire_worker(prev)

        worker = SteamGridDbCoverWorker(name, sgdb_id, api_key)
        self._sgdb_workers[name] = worker
        worker.cover_ready.connect(
            lambda gname, cover_path, source_url, w=worker: self._on_sgdb_cover_finished(
                w, gname, cover_path, source_url
            )
        )
        worker.finished.connect(lambda w=worker: self._release_worker(w))
        worker.start()
        return True

    def _on_metadata_finished(
        self, worker: Any, game_name: str, payload: Any, *, replace_cover: bool = False
    ) -> None:
        self._release_worker(worker)
        if self._meta_workers.get(game_name) is not worker:
            return
        self._meta_workers.pop(game_name, None)
        self._batch_active.discard(game_name)
        self.fetch_state_changed.emit(game_name, False)

        unmatched = payload.get("unmatched_sources") if isinstance(payload, dict) else None
        if isinstance(unmatched, list) and unmatched:
            self.sources_unmatched.emit(game_name, list(unmatched))

        record = payload.get("record") if isinstance(payload, dict) else None
        if not isinstance(record, MetadataRecord):
            # 没有任何 ID 且搜索无可靠匹配时，sources_unmatched 已说明原因
            if not unmatched or any(worker.source_ids.values()):
                self.metadata_failed.emit(game_name, "all_sources_failed")
            self._pump_batch()
            return

        detail = payload.get("detail")
        if detail is None and isinstance(record.detail, GameDetail):
            detail = record.detail

        cover_path = str(payload.get("cover_path") or "")
        game_card = GameManager.get_game(game_name)
        if game_card:
            if isinstance(detail, GameDetail):
                if "banner" in game_card.meta_locks and game_card.detail_id:
                    prev_detail = self._detail_store.load(game_card.detail_id)
                    if prev_detail.banner.local_path:
                        detail.banner = prev_detail.banner
                known_id = game_card.detail_id if self._detail_store.is_valid_id(game_card.detail_id) else ""
                try:
                    game_card.detail_id = self._detail_store.save(known_id, detail)
                except OSError as exc:
                    logger.error("[Metadata] 保存 '%s' 的详细资料失败: %s", game_name, exc)
                    self.metadata_failed.emit(game_name, "save_failed")
                    self._pump_batch()
                    return

            _, priorities, _, language = self._read_metadata_options()
            orders = effective_field_priorities(language, priorities)
            if "original_title" not in game_card.meta_locks:
                eff_og = (
                    resolve_effective_original_title(game_card, detail, orders["name"])
                    if isinstance(detail, GameDetail)
                    else ""
                ) or (record.original_title or record.title)
                if eff_og:
                    game_card.ogtitle = eff_og

            if "cover" not in game_card.meta_locks:
                # 无法区分手动与自动封面，已有有效封面文件时一律保留
                has_existing_cover = bool(game_card.cover_path and Path(game_card.cover_path).is_file())
                if cover_path and (replace_cover or not has_existing_cover):
                    game_card.cover_path = cover_path
                    if record.cover_url:
                        game_card.cover_source_url = record.cover_url
                elif record.cover_url and not game_card.cover_source_url and not has_existing_cover:
                    game_card.cover_source_url = record.cover_url

            if "developers" not in game_card.meta_locks:
                eff_devs = (
                    resolve_effective_developers(game_card, detail, orders["developers"])
                    if isinstance(detail, GameDetail)
                    else []
                ) or list(record.developers)
                if eff_devs:
                    game_card.developers = list(eff_devs)

            locked_sources = set(game_card.meta_locked_sources)
            # 抓取标签仅写入 GameDetail，不改动用户自己的 card.tags；锁定源 ID 不得改写
            for src in SUPPORTED_SOURCES:
                if src in locked_sources:
                    continue
                if not getattr(game_card, src, "") and record.source_ids.get(src):
                    setattr(game_card, src, record.source_ids[src])

            GameManager.update_game(game_name, game_card.to_dict())

        self.metadata_updated.emit(game_name)
        self._pump_batch()

    def _on_sgdb_cover_finished(
        self, worker: Any, game_name: str, cover_path: str, source_url: str
    ) -> None:
        self._release_worker(worker)
        if self._sgdb_workers.get(game_name) is not worker:
            return
        self._sgdb_workers.pop(game_name, None)

        if not cover_path:
            logger.warning("No SteamGridDB cover was downloaded for %s.", game_name)
            return

        game_card = GameManager.get_game(game_name)
        if not game_card:
            return
        if "cover" in game_card.meta_locks:
            logger.info("[Metadata] 游戏 '%s' 封面已锁定，跳过 SteamGridDB 覆盖", game_name)
            return

        game_card.cover_path = cover_path
        game_card.cover_source_url = source_url
        GameManager.update_game(game_name, game_card.to_dict())
        self.metadata_updated.emit(game_name)

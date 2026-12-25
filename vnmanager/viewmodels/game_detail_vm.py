from __future__ import annotations

import copy
import hashlib
import logging
from pathlib import Path
import re
import shutil
from typing import Any, Callable, Optional
from urllib.parse import quote

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QObject,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QImageReader

from core import config
from core.config import QT_TRANSLATE_NOOP
from core.game_manager import GameManager
from core.metadata.detail import DetailTag, GameDetail
from core.metadata.detail_store import DetailStore
from core.metadata.id_parser import parse_source_id
from core.metadata.merger import (
    SUPPORTED_SOURCES,
    effective_field_priorities,
)
from core.metadata.tag_translation import translate_tag
from core.model.game_notes import (
    add_note as _add_note,
    delete_note as _delete_note,
    format_notes_for_display,
    set_note_public as _set_note_public,
    update_note as _update_note,
)
from core.metadata.user_overrides import (
    SELECTABLE_SOURCE_FIELDS,
    available_sources_for_field,
    has_effective_detail,
    normalize_lock_value,
    normalize_meta_field_sources,
    normalize_meta_locked_sources,
    resolve_effective_banner_path,
    resolve_effective_description,
    resolve_effective_developers,
    resolve_effective_engine,
    resolve_effective_length_minutes,
    resolve_effective_original_title,
    resolve_effective_release_date,
    resolve_effective_tags,
)
from core.model.game_card import GameCard
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils
from services.desktop_service import DesktopService
from services.game_metadata_service import GameMetadataService
from services.metadata.detail_asset_cache import DetailAssetCacheService
from services.metadata.workers import MetadataSearchWorker
from services.settings_service import SettingsService
from services.workers.vndb_workers import VndbSearchWorker
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_SPOILER_BLOCK_RE = re.compile(r"\[spoiler\](.*?)\[/spoiler\]", re.IGNORECASE | re.DOTALL)
_URL_TAG_RE = re.compile(r"\[url=([^\]]+)\](.*?)\[/url\]", re.IGNORECASE | re.DOTALL)
_URL_PLAIN_RE = re.compile(r"\[url\](.*?)\[/url\]", re.IGNORECASE | re.DOTALL)
_GENERIC_TAG_RE = re.compile(
    r"\[/?(?:b|i|u|s|code|quote|raw|size|color|center|left|right|img)(?:=[^\]]*)?\]",
    re.IGNORECASE,
)
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

_ROLE_LABELS_EN = {
    "main": QT_TRANSLATE_NOOP("GameDetailViewModel", "Protagonist"),
    "primary": QT_TRANSLATE_NOOP("GameDetailViewModel", "Main Character"),
    "side": QT_TRANSLATE_NOOP("GameDetailViewModel", "Side Character"),
    "appears": QT_TRANSLATE_NOOP("GameDetailViewModel", "Appears"),
}

_LENGTH_TIERS = {
    1: QT_TRANSLATE_NOOP("GameDetailViewModel", "Very short (< 2h)"),
    2: QT_TRANSLATE_NOOP("GameDetailViewModel", "Short (2 - 10h)"),
    3: QT_TRANSLATE_NOOP("GameDetailViewModel", "Medium (10 - 30h)"),
    4: QT_TRANSLATE_NOOP("GameDetailViewModel", "Long (30 - 50h)"),
    5: QT_TRANSLATE_NOOP("GameDetailViewModel", "Very long (> 50h)"),
}

_SOURCE_LABELS = {
    "vndb": QT_TRANSLATE_NOOP("GameDetailViewModel", "VNDB"),
    "bangumi": QT_TRANSLATE_NOOP("GameDetailViewModel", "Bangumi"),
    "ymgal": QT_TRANSLATE_NOOP("GameDetailViewModel", "Ymgal"),
}

_SOURCE_URL_TEMPLATES = {
    "vndb": "https://vndb.org/{id}",
    "bangumi": "https://bgm.tv/subject/{id}",
    "ymgal": "https://www.ymgal.games/GA{id}",
}

# 制作职位显示顺序与 VNDB / Bangumi 映射
_STAFF_ROLE_ORDER = (
    "Scenario",
    "Director",
    "Character Design",
    "Art",
    "Music",
    "Songs",
    "Translator",
    "Editor",
    "QA",
    "Staff",
)

_STAFF_ROLE_DISPLAY = {
    "Scenario": QT_TRANSLATE_NOOP("GameDetailViewModel", "Scenario"),
    "Director": QT_TRANSLATE_NOOP("GameDetailViewModel", "Director"),
    "Character Design": QT_TRANSLATE_NOOP("GameDetailViewModel", "Character Design"),
    "Art": QT_TRANSLATE_NOOP("GameDetailViewModel", "Art"),
    "Music": QT_TRANSLATE_NOOP("GameDetailViewModel", "Music"),
    "Songs": QT_TRANSLATE_NOOP("GameDetailViewModel", "Songs"),
    "Translator": QT_TRANSLATE_NOOP("GameDetailViewModel", "Translator"),
    "Editor": QT_TRANSLATE_NOOP("GameDetailViewModel", "Editor"),
    "QA": QT_TRANSLATE_NOOP("GameDetailViewModel", "QA"),
    "Staff": QT_TRANSLATE_NOOP("GameDetailViewModel", "Staff"),
}

_STAFF_ROLE_MAP = {
    "scenario": "Scenario",
    "script": "Scenario",
    "剧本": "Scenario",
    "脚本": "Scenario",
    "原案": "Scenario",
    "企画": "Scenario",
    "director": "Director",
    "导演": "Director",
    "监督": "Director",
    "chardesign": "Character Design",
    "character design": "Character Design",
    "人物设定": "Character Design",
    "人设": "Character Design",
    "art": "Art",
    "illustration": "Art",
    "原画": "Art",
    "插画": "Art",
    "music": "Music",
    "音乐": "Music",
    "作曲": "Music",
    "编曲": "Music",
    "songs": "Songs",
    "主题歌": "Songs",
    "演唱": "Songs",
    "作词": "Songs",
    "translator": "Translator",
    "translation": "Translator",
    "翻译": "Translator",
    "editor": "Editor",
    "编辑": "Editor",
    "校对": "Editor",
    "qa": "QA",
    "测试": "QA",
    "staff": "Staff",
}


# 编辑资料页字段顺序、显示名与控件类型
_EDIT_FIELD_SPECS: tuple[tuple[str, str, str], ...] = (
    ("original_title", QT_TRANSLATE_NOOP("GameDetailViewModel", "Original Title"), "text"),
    ("description", QT_TRANSLATE_NOOP("GameDetailViewModel", "Synopsis"), "textarea"),
    ("developers", QT_TRANSLATE_NOOP("GameDetailViewModel", "Developers"), "text"),
    ("release_date", QT_TRANSLATE_NOOP("GameDetailViewModel", "Release Date"), "date"),
    ("tags", QT_TRANSLATE_NOOP("GameDetailViewModel", "Tags"), "text"),
    ("cover", QT_TRANSLATE_NOOP("GameDetailViewModel", "Cover"), "image"),
    ("banner", QT_TRANSLATE_NOOP("GameDetailViewModel", "Banner"), "image"),
    ("length_minutes", QT_TRANSLATE_NOOP("GameDetailViewModel", "Length (minutes)"), "spinbox"),
    ("engine", QT_TRANSLATE_NOOP("GameDetailViewModel", "Engine"), "text"),
)


def _is_sgdb_id(raw_id: str) -> bool:
    return str(raw_id or "").strip().lower().startswith("sgdb")


def strip_bbcode(text: str, *, show_spoilers: bool = False) -> tuple[str, bool]:
    """将 VNDB BBCode 安全转为纯文本，并返回是否包含剧透内容。"""
    raw = str(text or "")
    if not raw:
        return "", False

    has_spoiler = bool(_SPOILER_BLOCK_RE.search(raw))

    def _replace_spoiler(match: re.Match[str]) -> str:
        return match.group(1) if show_spoilers else ""

    out = _SPOILER_BLOCK_RE.sub(_replace_spoiler, raw)
    out = _URL_TAG_RE.sub(lambda m: m.group(2).strip() or m.group(1).strip(), out)
    out = _URL_PLAIN_RE.sub(lambda m: m.group(1).strip(), out)
    out = _GENERIC_TAG_RE.sub("", out)
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    out = _MULTI_NEWLINE_RE.sub("\n\n", out).strip()
    return out, has_spoiler


def translate_character_role(role: str, tr_fn: Callable[[str], str]) -> str:
    """将 VNDB 英文角色身份或 Bangumi 中文身份统一映射为当前语言文本。"""
    raw = str(role or "").strip()
    if not raw:
        return ""
    lower = raw.lower()
    if lower in _ROLE_LABELS_EN:
        return tr_fn(_ROLE_LABELS_EN[lower])
    if raw == "主角":
        return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "Protagonist"))
    if raw == "配角":
        return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "Side Character"))
    if raw == "客串":
        return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "Appears"))
    return raw


def format_length_text(length_minutes: int, length_tier: int, tr_fn: Callable[[str], str]) -> str:
    """优先用 length_minutes 格式化预计时长，缺失时回落到 VNDB 档位。"""
    mins = int(length_minutes or 0)
    if mins > 0:
        hours = mins // 60
        rem = mins % 60
        if hours > 0 and rem > 0:
            return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "~{0}h {1}m")).format(hours, rem)
        if hours > 0:
            return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "~{0}h")).format(hours)
        return tr_fn(QT_TRANSLATE_NOOP("GameDetailViewModel", "~{0}m")).format(rem)
    tier = int(length_tier or 0)
    if tier in _LENGTH_TIERS:
        return tr_fn(_LENGTH_TIERS[tier])
    return ""


def _local_file_url(path: str) -> str:
    clean = str(path or "").strip()
    return QUrl.fromLocalFile(clean).toString() if clean else ""


def _format_source_url(source: str, raw_id: str) -> str:
    parsed = parse_source_id(source, raw_id)
    if not parsed:
        return ""
    tpl = _SOURCE_URL_TEMPLATES.get(source, "")
    return tpl.format(id=parsed) if tpl else ""


def _normalize_search_thumb(entry: dict[str, Any]) -> str:
    local_path = str(entry.get("local_temp_path") or "").strip()
    return _local_file_url(local_path) if local_path else ""


class GameDetailViewModel(QObject):
    """游戏详情页视图模型：只读资料、评分短评自动保存、资产按需缓存与三源匹配面板。"""

    gameNameChanged = Signal()
    detailChanged = Signal()
    fetchStateChanged = Signal()
    userFieldsChanged = Signal()
    myRatingChanged = Signal(str, int)
    assetsChanged = Signal()
    spoilersChanged = Signal()
    revealedImagesChanged = Signal()
    matchSheetChanged = Signal()
    matchFormChanged = Signal()
    matchSearchChanged = Signal()
    manualMatchApplied = Signal(str, str)
    toastRequested = Signal(str, str)

    def __init__(
        self,
        *,
        detail_store: Optional[DetailStore] = None,
        metadata_service: Optional[GameMetadataService] = None,
        asset_cache: Optional[DetailAssetCacheService] = None,
        language_manager: Optional[LanguageManager] = None,
        settings: Optional[SettingsManager] = None,
        url_opener: Callable[[str], Any] = DesktopService.open_url,
        vndb_search_factory: Callable[..., Any] = VndbSearchWorker,
        metadata_search_factory: Callable[..., Any] = MetadataSearchWorker,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._detail_store = detail_store or DetailStore()
        self._metadata_service = metadata_service or GameMetadataService.get_instance()
        self._asset_cache = asset_cache or DetailAssetCacheService.get_instance()
        self._language_manager = language_manager or LanguageManager.get_instance()
        self._settings_override = settings
        self._url_opener = url_opener
        self._vndb_search_factory = vndb_search_factory
        self._metadata_search_factory = metadata_search_factory

        self._game_name = ""
        self._load_gen = 0
        self._card: Optional[GameCard] = None
        self._detail: GameDetail = GameDetail()
        self._has_detail = False

        self._fetching = False
        self._error_text = ""
        self._unmatched_warning_text = ""

        self._my_rating = 0
        self._comment = ""
        self._private_comment = False

        self._show_spoiler_tags = False
        self._show_spoiler_desc = False
        self._revealed_char_spoilers: set[str] = set()
        self._revealed_urls: set[str] = set()
        self._failed_urls: set[str] = set()
        self._cached_urls: dict[str, str] = {}
        self._asset_revision = 0
        self._characters_requested = False
        self._screenshots_requested = False

        self._match_tab = 0
        self._match_form_revision = 0
        self._match_inputs: dict[str, str] = {s: "" for s in SUPPORTED_SOURCES}
        self._match_errors: dict[str, str] = {s: "" for s in SUPPORTED_SOURCES}
        self._match_replace_cover = False
        self._vndb_was_sgdb = False
        self._draft_search_title = ""
        self._draft_locks: dict[str, Any] = {}
        self._draft_field_sources: dict[str, str] = {}
        self._draft_locked_sources: list[str] = []
        self._draft_field_errors: dict[str, str] = {}
        self._draft_raw_dates: dict[str, str] = {}
        self._draft_local_cover_src = ""
        self._draft_local_banner_src = ""
        self._match_submit_error = ""
        self._initial_source_ids: dict[str, str] = {s: "" for s in SUPPORTED_SOURCES}
        self._initial_search_title = ""
        self._initial_locks: dict[str, Any] = {}
        self._initial_cover_source = ""
        self._initial_locked_sources: list[str] = []
        self._search_results: dict[str, list[dict[str, Any]]] = {s: [] for s in SUPPORTED_SOURCES}
        self._search_loading: dict[str, bool] = {s: False for s in SUPPORTED_SOURCES}
        self._search_done: dict[str, bool] = {s: False for s in SUPPORTED_SOURCES}
        self._search_tokens: dict[str, int] = {s: 0 for s in SUPPORTED_SOURCES}
        self._search_workers: dict[str, Any] = {}
        self._retired_workers: set[Any] = set()

        self._disposed = False
        GameManager.game_renamed.subscribe(self._on_game_renamed_event)
        self.destroyed.connect(self.dispose)

        self._metadata_service.metadata_updated.connect(self._on_metadata_updated)
        self._metadata_service.metadata_failed.connect(self._on_metadata_failed)
        self._metadata_service.fetch_state_changed.connect(self._on_fetch_state_changed)
        self._metadata_service.sources_unmatched.connect(self._on_sources_unmatched)
        self._asset_cache.asset_ready.connect(self._on_asset_ready)
        self._asset_cache.asset_failed.connect(self._on_asset_failed)
        self._language_manager.languageChanged.connect(self._on_language_changed)

    @Slot()
    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        GameManager.game_renamed.unsubscribe(self._on_game_renamed_event)
        self._cancel_all_searches()

    @property
    def _settings(self) -> SettingsManager:
        return self._settings_override if self._settings_override is not None else SettingsManager()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameDetailViewModel", text)

    def _resolved_language(self) -> str:
        return self._language_manager.get_resolved_code()

    def _user_priorities(self) -> Optional[dict[str, list[str]]]:
        raw = SettingsService.read(
            self._settings,
            f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_FIELD_PRIORITIES}",
        )
        return raw if isinstance(raw, dict) else None

    def _bump_assets(self) -> None:
        self._asset_revision += 1
        self.assetsChanged.emit()

    def _error_message(self, reason: str) -> str:
        raw = str(reason or "").strip()
        if not raw:
            return ""
        if raw == "all_sources_failed":
            return self._tr("Failed to fetch metadata from all enabled sources.")
        if raw == "no_enabled_source":
            return self._tr("No metadata sources are enabled. Enable one in Settings.")
        if raw == "save_failed":
            return self._tr("Failed to save game metadata to disk.")
        if raw.startswith("invalid_id:"):
            src = raw.split(":", 1)[1].strip().lower()
            label = self._tr(_SOURCE_LABELS[src]) if src in _SOURCE_LABELS else src.upper()
            return self._tr("Invalid {0} ID or URL.").format(label)
        return self._tr("Metadata fetch failed: {0}").format(raw)

    def _on_language_changed(self) -> None:
        self.detailChanged.emit()
        self._bump_assets()

    # ---------- 基本属性与加载 ----------

    gameName = Property(str, lambda self: self._game_name, notify=gameNameChanged)
    hasDetail = Property(bool, lambda self: self._has_detail, notify=detailChanged)
    fetching = Property(bool, lambda self: self._fetching, notify=fetchStateChanged)
    errorText = Property(str, lambda self: self._error_text, notify=fetchStateChanged)
    unmatchedWarningText = Property(str, lambda self: self._unmatched_warning_text, notify=fetchStateChanged)
    assetRevision = Property(int, lambda self: self._asset_revision, notify=assetsChanged)

    def _compute_has_detail(self, detail: GameDetail) -> bool:
        return has_effective_detail(self._card, detail)

    def _load_card_and_detail(self, name: str, *, reset_view_state: bool) -> None:
        card = GameManager.get_game(name) if name else None
        self._card = card
        if card is not None and card.detail_id:
            self._detail = self._detail_store.load(card.detail_id)
        else:
            self._detail = GameDetail()
        self._has_detail = self._compute_has_detail(self._detail)

        if card is not None:
            self._my_rating = int(card.my_rating or 0)
            self._comment = str(card.comment or "")
            self._private_comment = bool(card.private_comment)
        else:
            self._my_rating = 0
            self._comment = ""
            self._private_comment = False

        if reset_view_state:
            self._show_spoiler_tags = False
            self._show_spoiler_desc = False
            self._revealed_char_spoilers.clear()
            self._revealed_urls.clear()
            self._failed_urls.clear()
            self._cached_urls.clear()
            self._characters_requested = False
            self._screenshots_requested = False
            self._error_text = ""
            self._unmatched_warning_text = ""

        self._fetching = bool(name and self._metadata_service.is_fetching(name))
        self.detailChanged.emit()
        self.userFieldsChanged.emit()
        self._bump_assets()
        self.fetchStateChanged.emit()
        if reset_view_state:
            self.spoilersChanged.emit()
            self.revealedImagesChanged.emit()

    @Slot(str)
    def load(self, name: str) -> None:
        clean = str(name or "").strip()
        if clean == self._game_name and self._card is not None:
            self._load_card_and_detail(clean, reset_view_state=False)
            return

        self._cancel_all_searches()
        self._load_gen += 1
        self._game_name = clean
        self.gameNameChanged.emit()
        self._load_card_and_detail(clean, reset_view_state=True)

    @Slot()
    def clear(self) -> None:
        self._cancel_all_searches()
        self._load_gen += 1
        self._game_name = ""
        self._card = None
        self._detail = GameDetail()
        self._has_detail = False
        self._fetching = False
        self._error_text = ""
        self._unmatched_warning_text = ""
        self._my_rating = 0
        self._comment = ""
        self._private_comment = False
        self._revealed_char_spoilers.clear()
        self._revealed_urls.clear()
        self._failed_urls.clear()
        self._cached_urls.clear()
        self._characters_requested = False
        self._screenshots_requested = False
        self.gameNameChanged.emit()
        self.detailChanged.emit()
        self.userFieldsChanged.emit()
        self._bump_assets()
        self.fetchStateChanged.emit()

    def _on_game_renamed_event(self, old_name: str, new_name: str) -> None:
        self.onGameRenamed(old_name, new_name)

    @Slot(str, str)
    def onGameRenamed(self, old_name: str, new_name: str) -> None:
        """在 update_game 改名后同步切换绑定名。"""
        if not old_name or not new_name or old_name == new_name:
            return
        if self._game_name != old_name:
            return
        self._game_name = new_name
        if self._card is not None:
            self._card.name = new_name
        self.gameNameChanged.emit()
        self._load_card_and_detail(new_name, reset_view_state=False)

    @Slot()
    def refresh(self) -> None:
        if not self._game_name:
            return
        self._load_card_and_detail(self._game_name, reset_view_state=False)

    # ---------- 横幅与外部链接 ----------

    def _banner_info(self) -> tuple[str, bool]:
        if self._card is None:
            return "", False
        banner_path = resolve_effective_banner_path(self._card, self._detail)
        if banner_path and Path(banner_path).is_file():
            return _local_file_url(banner_path), False
        # 锁定横幅文件不存在时，回退到手动/自动横幅或封面
        for fallback in (self._card.layout_path, self._detail.banner.local_path):
            clean = str(fallback or "").strip()
            if clean and Path(clean).is_file():
                return _local_file_url(clean), False
        cover_path = SystemUtils.get_cover_path(self._card.cover_path, self._card.vndb)
        if cover_path:
            return _local_file_url(cover_path), True
        return "", False

    bannerUrl = Property(str, lambda self: self._banner_info()[0], notify=detailChanged)
    bannerIsFallbackCover = Property(bool, lambda self: self._banner_info()[1], notify=detailChanged)

    def _get_source_ids(self) -> dict[str, str]:
        if self._card is None:
            return {"vndb": "", "bangumi": "", "ymgal": ""}
        return {
            "vndb": str(self._card.vndb or "").strip(),
            "bangumi": str(self._card.bangumi or "").strip(),
            "ymgal": str(self._card.ymgal or "").strip(),
        }

    sourceIds = Property("QVariantMap", _get_source_ids, notify=detailChanged)

    def _get_external_links(self) -> list[dict[str, str]]:
        if self._card is None:
            return []
        links: list[dict[str, str]] = []
        ids = self._get_source_ids()
        vndb_id = ids["vndb"]
        if vndb_id and _is_sgdb_id(vndb_id):
            raw = vndb_id[4:].lstrip(":")
            if raw.isdigit():
                links.append({
                    "title": "SteamGridDB",
                    "url": config.SGDB_SITE_URL.format(sgdbid=int(raw)),
                })
        else:
            for src in SUPPORTED_SOURCES:
                sid = ids[src]
                url = _format_source_url(src, sid)
                if url:
                    links.append({
                        "title": self._tr(_SOURCE_LABELS[src]),
                        "url": url,
                    })
        if vndb_id and not _is_sgdb_id(vndb_id):
            jp_encoded = quote(self._card.ogtitle or self._card.name or self._game_name)
            links.append({
                "title": "ErogameScape",
                "url": config.EGS_SITE_URL.format(jpname=jp_encoded),
            })
            links.append({
                "title": "EGS_V2",
                "url": config.EGS_V2_SITE_URL.format(jpname=jp_encoded),
            })
        return links

    externalLinks = Property("QVariantList", _get_external_links, notify=detailChanged)

    # ---------- 概览资料 ----------

    def _description_info(self) -> tuple[str, bool]:
        lang = self._resolved_language()
        priorities = effective_field_priorities(lang, self._user_priorities())
        raw = resolve_effective_description(
            self._card,
            self._detail,
            lang,
            user_order=priorities.get("description"),
        )
        return strip_bbcode(raw, show_spoilers=self._show_spoiler_desc)

    descriptionText = Property(str, lambda self: self._description_info()[0], notify=detailChanged)
    descriptionHasSpoiler = Property(bool, lambda self: self._description_info()[1], notify=detailChanged)
    showSpoilerDesc = Property(bool, lambda self: self._show_spoiler_desc, notify=spoilersChanged)
    showSpoilerTags = Property(bool, lambda self: self._show_spoiler_tags, notify=spoilersChanged)

    @Slot(bool)
    def setShowSpoilerDesc(self, show: bool) -> None:
        val = bool(show)
        if val == self._show_spoiler_desc:
            return
        self._show_spoiler_desc = val
        self.spoilersChanged.emit()
        self.detailChanged.emit()

    @Slot(bool)
    def setShowSpoilerTags(self, show: bool) -> None:
        val = bool(show)
        if val == self._show_spoiler_tags:
            return
        self._show_spoiler_tags = val
        self.spoilersChanged.emit()

    @Slot(str, result=bool)
    def isCharacterSpoilerRevealed(self, char_id: str) -> bool:
        return str(char_id or "").strip() in self._revealed_char_spoilers

    @Slot(str, bool)
    def setCharacterSpoilerRevealed(self, char_id: str, revealed: bool) -> None:
        key = str(char_id or "").strip()
        if not key:
            return
        if revealed:
            self._revealed_char_spoilers.add(key)
        else:
            self._revealed_char_spoilers.discard(key)
        self.spoilersChanged.emit()

    def _get_ratings(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for src in SUPPORTED_SOURCES:
            val = self._detail.ratings.get(src)
            if isinstance(val, (int, float)) and val > 0:
                out.append({
                    "source": src,
                    "label": self._tr(_SOURCE_LABELS[src]),
                    "value": f"{float(val):.2f}",
                })
        return out

    def _field_order(self, field: str) -> list[str]:
        return effective_field_priorities(self._resolved_language(), self._user_priorities())[field]

    def _effective_length_text(self) -> str:
        eff_minutes = resolve_effective_length_minutes(self._card, self._detail)
        locked = self._card is not None and "length_minutes" in self._card.meta_locks
        tier = 0 if locked else self._detail.length
        return format_length_text(eff_minutes, tier, self._tr)

    def _get_display_name(self) -> str:
        if self._card is None:
            return self._game_name
        context = GameMetadataService.read_title_display_context(self._settings)
        return GameMetadataService.resolve_card_display_title(
            self._card, context=context, detail=self._detail
        )

    ratings = Property("QVariantList", _get_ratings, notify=detailChanged)
    displayName = Property(str, _get_display_name, notify=detailChanged)
    originalTitle = Property(
        str,
        lambda self: resolve_effective_original_title(self._card, self._detail, self._field_order("name")),
        notify=detailChanged,
    )
    developers = Property(
        "QStringList",
        lambda self: resolve_effective_developers(self._card, self._detail, self._field_order("developers")),
        notify=detailChanged,
    )
    releaseDate = Property(
        str,
        lambda self: resolve_effective_release_date(self._card, self._detail),
        notify=detailChanged,
    )
    engine = Property(
        str,
        lambda self: resolve_effective_engine(self._card, self._detail),
        notify=detailChanged,
    )
    estimatedLength = Property(
        str,
        lambda self: self._effective_length_text(),
        notify=detailChanged,
    )

    def _get_detail_tags_bundle(self) -> tuple[list[dict[str, Any]], int]:
        lang = self._resolved_language()
        effective_tags = resolve_effective_tags(self._card, self._detail)
        visible: list[dict[str, Any]] = []
        hidden: list[dict[str, Any]] = []
        for tag in effective_tags:
            is_hidden = bool(tag.spoiler > 0 or tag.sensitive)
            (hidden if is_hidden else visible).append({
                "name": tag.name,
                "label": translate_tag(tag.name, lang),
                "spoiler": int(tag.spoiler or 0),
                "sensitive": bool(tag.sensitive),
                "category": tag.category,
                "hidden": is_hidden,
            })
        # 剧透标签排在末尾，展开时已显示的标签不移位
        return visible + hidden, len(hidden)

    detailTags = Property("QVariantList", lambda self: self._get_detail_tags_bundle()[0], notify=detailChanged)
    hiddenTagCount = Property(int, lambda self: self._get_detail_tags_bundle()[1], notify=detailChanged)

    # ---------- 我的评分与短评 ----------

    myRating = Property(int, lambda self: self._my_rating, notify=userFieldsChanged)
    comment = Property(str, lambda self: self._comment, notify=userFieldsChanged)
    privateComment = Property(bool, lambda self: self._private_comment, notify=userFieldsChanged)

    def _get_notes(self) -> list[dict[str, Any]]:
        if self._card is None:
            return []
        return format_notes_for_display(self._card.notes, self._card.public_note_id)

    notes = Property("QVariantList", _get_notes, notify=userFieldsChanged)

    def _apply_notes_state(
        self,
        next_notes: list[dict[str, str]],
        next_public_id: str,
        next_comment: str,
    ) -> None:
        if self._card is None or not self._game_name:
            return
        self._card.notes = next_notes
        self._card.public_note_id = next_public_id
        self._card.comment = next_comment
        self._comment = next_comment
        GameManager.update_game(
            self._game_name,
            {
                "notes": next_notes,
                "public_note_id": next_public_id,
                "comment": next_comment,
            },
        )
        self.userFieldsChanged.emit()

    @Slot(str, bool, result=bool)
    def addNote(self, text: str, is_public: bool) -> bool:
        if self._card is None or not self._game_name:
            return False
        ok, next_notes, next_public, next_comment = _add_note(
            self._card.notes,
            self._card.public_note_id,
            text,
            bool(is_public),
        )
        if not ok:
            return False
        self._apply_notes_state(next_notes, next_public, next_comment)
        return True

    @Slot(str, str, result=bool)
    def updateNote(self, note_id: str, text: str) -> bool:
        if self._card is None or not self._game_name:
            return False
        ok, next_notes, next_public, next_comment = _update_note(
            self._card.notes,
            self._card.public_note_id,
            note_id,
            text,
        )
        if not ok:
            return False
        self._apply_notes_state(next_notes, next_public, next_comment)
        return True

    @Slot(str, result=bool)
    def deleteNote(self, note_id: str) -> bool:
        if self._card is None or not self._game_name:
            return False
        ok, next_notes, next_public, next_comment = _delete_note(
            self._card.notes,
            self._card.public_note_id,
            note_id,
        )
        if not ok:
            return False
        self._apply_notes_state(next_notes, next_public, next_comment)
        return True

    @Slot(str, bool, result=bool)
    def setNotePublic(self, note_id: str, is_public: bool) -> bool:
        if self._card is None or not self._game_name:
            return False
        ok, next_notes, next_public, next_comment = _set_note_public(
            self._card.notes,
            self._card.public_note_id,
            note_id,
            bool(is_public),
        )
        if not ok:
            return False
        self._apply_notes_state(next_notes, next_public, next_comment)
        return True

    @Slot(int)
    def setMyRating(self, value: int) -> None:
        if not self._game_name or self._card is None:
            return
        try:
            clamped = max(0, min(10, int(value or 0)))
        except (TypeError, ValueError):
            clamped = 0
        if clamped == self._my_rating:
            return
        self._my_rating = clamped
        self._card.my_rating = clamped
        GameManager.update_game(self._game_name, {"my_rating": clamped})
        self.userFieldsChanged.emit()
        self.myRatingChanged.emit(self._game_name, clamped)

    @Slot(bool)
    def setPrivateComment(self, private: bool) -> None:
        if not self._game_name or self._card is None:
            return
        val = bool(private)
        if val == self._private_comment:
            return
        self._private_comment = val
        self._card.private_comment = val
        GameManager.update_game(self._game_name, {"private_comment": val})
        self.userFieldsChanged.emit()

    # ---------- 敏感图片揭示与按需缓存 ----------

    def _blur_enabled(self) -> bool:
        return bool(
            SettingsService.read(
                self._settings,
                f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BLUR_SENSITIVE}",
            )
        )

    @Slot(str)
    def revealImage(self, url: str) -> None:
        clean = str(url or "").strip()
        if not clean or clean in self._revealed_urls:
            return
        self._revealed_urls.add(clean)
        self.revealedImagesChanged.emit()
        self._bump_assets()

    @Slot(str, result=bool)
    def isImageRevealed(self, url: str) -> bool:
        return str(url or "").strip() in self._revealed_urls

    def _resolve_image_state(
        self,
        url: str,
        local_path: str,
        sensitive: bool,
        category: str,
    ) -> dict[str, Any]:
        clean_url = str(url or "").strip()
        local = str(local_path or "").strip()
        if not local and clean_url:
            local = self._cached_urls.get(clean_url) or self._asset_cache.cached_path(clean_url, category)
            if local:
                self._cached_urls[clean_url] = local
        failed = bool(clean_url and not local and clean_url in self._failed_urls)
        is_blurred = bool(sensitive and self._blur_enabled() and clean_url not in self._revealed_urls)
        return {
            "url": clean_url,
            "localUrl": _local_file_url(local) if local else "",
            "loading": bool(clean_url and not local and not failed),
            "failed": failed,
            "sensitive": bool(sensitive),
            "blurred": is_blurred,
        }

    @Slot(str, str, bool, str, result="QVariantMap")
    def imageState(
        self,
        url: str,
        local_path: str,
        sensitive: bool,
        category: str,
    ) -> dict[str, Any]:
        """按 URL 查询最新缓存与模糊状态，避免单图就绪时重建整个列表模型。"""
        return self._resolve_image_state(url, local_path, sensitive, category)

    def _get_characters(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ch in self._detail.characters:
            desc_safe, has_spoiler = strip_bbcode(ch.description, show_spoilers=False)
            desc_full, _ = strip_bbcode(ch.description, show_spoilers=True)
            out.append({
                "source": ch.source,
                "id": ch.id,
                "name": ch.name,
                "originalName": ch.original_name,
                "role": translate_character_role(ch.role, self._tr),
                "voiceActors": list(ch.voice_actors),
                "voiceActorsText": ", ".join(ch.voice_actors),
                "description": desc_safe,
                "descriptionFull": desc_full,
                "hasSpoiler": has_spoiler,
                "birthday": ch.birthday,
                "bloodType": ch.blood_type,
                "height": int(ch.height or 0),
                "weight": int(ch.weight or 0),
                "measurements": ch.measurements,
                "imageUrl": str(ch.image.url or ch.image.thumbnail_url or "").strip(),
                "localImagePath": str(ch.image.local_path or "").strip(),
                "sensitive": bool(ch.image.sensitive),
            })
        return out

    characters = Property("QVariantList", _get_characters, notify=detailChanged)

    def _get_screenshots(self) -> list[dict[str, Any]]:
        return [
            {
                "url": str(sc.url or sc.thumbnail_url or "").strip(),
                "localImagePath": str(sc.local_path or "").strip(),
                "sensitive": bool(sc.sensitive),
            }
            for sc in self._detail.screenshots
        ]

    screenshots = Property("QVariantList", _get_screenshots, notify=detailChanged)

    def _get_staff_groups(self) -> list[dict[str, Any]]:
        grouped: dict[str, list[dict[str, str]]] = {}
        seen_by_role: dict[str, set[tuple[str, str]]] = {}
        for person in self._detail.staff:
            raw_role = str(person.role or "").strip()
            group_key = _STAFF_ROLE_MAP.get(raw_role.lower(), raw_role or "Staff")
            dedup_key = (str(person.name or "").strip(), str(person.note or "").strip())
            bucket = seen_by_role.setdefault(group_key, set())
            if dedup_key in bucket:
                continue
            bucket.add(dedup_key)
            grouped.setdefault(group_key, []).append({
                "name": person.name,
                "originalName": person.original_name,
                "role": raw_role,
                "note": person.note,
            })

        def _order_key(k: str) -> tuple[int, str]:
            try:
                return (_STAFF_ROLE_ORDER.index(k), k)
            except ValueError:
                return (len(_STAFF_ROLE_ORDER), k)

        groups: list[dict[str, Any]] = []
        for role_key in sorted(grouped.keys(), key=_order_key):
            label = self._tr(_STAFF_ROLE_DISPLAY[role_key]) if role_key in _STAFF_ROLE_DISPLAY else role_key
            groups.append({
                "role": label,
                "members": grouped[role_key],
            })
        return groups

    staffGroups = Property("QVariantList", _get_staff_groups, notify=detailChanged)

    @Slot()
    def requestCharacterImages(self) -> None:
        if not self._game_name or self._characters_requested:
            return
        self._characters_requested = True
        changed = False
        for ch in self._detail.characters:
            url = str(ch.image.url or ch.image.thumbnail_url or "").strip()
            if not url or ch.image.local_path:
                continue
            hit = self._asset_cache.request_asset(url, "characters")
            if hit:
                self._cached_urls[url] = hit
                changed = True
        if changed:
            self._bump_assets()

    @Slot()
    def requestScreenshots(self) -> None:
        if not self._game_name or self._screenshots_requested:
            return
        self._screenshots_requested = True
        changed = False
        for sc in self._detail.screenshots:
            url = str(sc.url or sc.thumbnail_url or "").strip()
            if not url or sc.local_path:
                continue
            hit = self._asset_cache.request_asset(url, "screenshots")
            if hit:
                self._cached_urls[url] = hit
                changed = True
        if changed:
            self._bump_assets()

    def _on_asset_ready(self, url: str, local_path: str) -> None:
        clean_url = str(url or "").strip()
        if not clean_url or not local_path or not self._detail_uses_url(clean_url):
            return
        self._failed_urls.discard(clean_url)
        self._cached_urls[clean_url] = local_path
        self._bump_assets()

    def _on_asset_failed(self, url: str) -> None:
        clean_url = str(url or "").strip()
        if not clean_url or not self._detail_uses_url(clean_url):
            return
        self._failed_urls.add(clean_url)
        self._bump_assets()

    def _detail_uses_url(self, url: str) -> bool:
        for ch in self._detail.characters:
            if ch.image.url == url or ch.image.thumbnail_url == url:
                return True
        for sc in self._detail.screenshots:
            if sc.url == url or sc.thumbnail_url == url:
                return True
        return False

    # ---------- 元数据抓取回调 ----------

    def _on_metadata_updated(self, game_name: str) -> None:
        if game_name != self._game_name:
            return
        self._error_text = ""
        # 重新匹配后允许按需重新下载新条目的头像与截图
        self._characters_requested = False
        self._screenshots_requested = False
        self._failed_urls.clear()
        self._cached_urls.clear()
        self._load_card_and_detail(game_name, reset_view_state=False)

    def _on_metadata_failed(self, game_name: str, reason: str) -> None:
        if game_name != self._game_name:
            return
        self._error_text = self._error_message(reason)
        self._fetching = bool(self._metadata_service.is_fetching(game_name))
        self.fetchStateChanged.emit()

    def _on_sources_unmatched(self, game_name: str, items: Any) -> None:
        if game_name != self._game_name:
            return
        no_match_labels: list[str] = []
        error_labels: list[str] = []
        for entry in list(items or []):
            if not isinstance(entry, dict):
                continue
            src = str(entry.get("source") or "").strip().lower()
            reason = str(entry.get("reason") or "").strip().lower()
            label = self._tr(_SOURCE_LABELS[src]) if src in _SOURCE_LABELS else src.upper()
            if not label:
                continue
            if reason != "no_match":
                if label not in error_labels:
                    error_labels.append(label)
            else:
                if label not in no_match_labels:
                    no_match_labels.append(label)

        parts: list[str] = []
        if no_match_labels:
            parts.append(
                self._tr("No reliable match found for: {0}.").format(", ".join(no_match_labels))
            )
        if error_labels:
            parts.append(
                self._tr("Search failed, please try again later: {0}.").format(", ".join(error_labels))
            )
        self._unmatched_warning_text = " ".join(parts)
        self.fetchStateChanged.emit()

    def _on_fetch_state_changed(self, game_name: str, fetching: bool) -> None:
        if game_name != self._game_name:
            return
        val = bool(fetching)
        if val == self._fetching:
            return
        self._fetching = val
        if val:
            self._error_text = ""
            self._unmatched_warning_text = ""
        self.fetchStateChanged.emit()

    # ---------- 匹配面板（草稿、字段锁、来源锁、本地图片） ----------

    def _make_draft_card(self) -> Optional[GameCard]:
        if self._card is None:
            return None
        draft = copy.deepcopy(self._card)
        draft.meta_locks = dict(self._draft_locks)
        draft.meta_field_sources = dict(self._draft_field_sources)
        draft.meta_locked_sources = list(self._draft_locked_sources)
        return draft

    def _bump_match_form(self) -> None:
        self._match_form_revision += 1
        self.matchFormChanged.emit()
        self.matchSheetChanged.emit()

    def _field_has_source_data(self, field: str) -> bool:
        if field in SELECTABLE_SOURCE_FIELDS:
            return bool(available_sources_for_field(self._detail, field))
        if field == "banner":
            return bool(self._detail.banner.local_path and Path(self._detail.banner.local_path).is_file())
        if field == "length_minutes":
            return bool(self._detail.length_minutes > 0 or self._detail.length > 0)
        if field == "engine":
            return bool(str(self._detail.engine or "").strip())
        return False

    def _effective_field_value(self, field: str, draft_card: Optional[GameCard]) -> Any:
        if draft_card is None:
            return 0 if field == "length_minutes" else ""
        lang = self._resolved_language()
        priorities = effective_field_priorities(lang, self._user_priorities())
        if field == "original_title":
            return resolve_effective_original_title(draft_card, self._detail, priorities["name"])
        if field == "description":
            return resolve_effective_description(
                draft_card, self._detail, lang, user_order=priorities.get("description")
            )
        if field == "developers":
            return ", ".join(
                resolve_effective_developers(draft_card, self._detail, priorities["developers"])
            )
        if field == "release_date":
            if field in self._draft_raw_dates:
                return self._draft_raw_dates[field]
            return resolve_effective_release_date(draft_card, self._detail)
        if field == "tags":
            return ", ".join(t.name for t in resolve_effective_tags(draft_card, self._detail))
        if field == "cover":
            if self._draft_local_cover_src:
                return self._draft_local_cover_src
            if "cover" in self._draft_locks:
                return str(self._draft_locks.get("cover") or "")
            return SystemUtils.get_cover_path(draft_card.cover_path, draft_card.vndb)
        if field == "banner":
            if self._draft_local_banner_src:
                return self._draft_local_banner_src
            return resolve_effective_banner_path(draft_card, self._detail)
        if field == "length_minutes":
            return resolve_effective_length_minutes(draft_card, self._detail)
        if field == "engine":
            return resolve_effective_engine(draft_card, self._detail)
        return ""

    def _build_match_fields(self) -> list[dict[str, Any]]:
        draft_card = self._make_draft_card()
        items: list[dict[str, Any]] = []
        for key, label_msgid, ctrl_type in _EDIT_FIELD_SPECS:
            val = self._effective_field_value(key, draft_card)
            avail = available_sources_for_field(self._detail, key)
            source_options = [
                {"value": "", "label": self._tr("Auto")},
                *[
                    {"value": src, "label": self._tr(_SOURCE_LABELS[src])}
                    for src in avail
                ],
            ]
            preview_url = ""
            if ctrl_type == "image" and isinstance(val, str) and val.strip():
                if Path(val.strip()).is_file():
                    preview_url = _local_file_url(val.strip())
            items.append({
                "key": key,
                "label": self._tr(label_msgid),
                "controlType": ctrl_type,
                "value": val,
                "locked": key in self._draft_locks,
                "availableSources": source_options if avail else [],
                "selectedSource": self._draft_field_sources.get(key, ""),
                "error": self._draft_field_errors.get(key, ""),
                "previewUrl": preview_url,
                "isSpoilerRisk": key == "tags",
            })
        return items

    def _compute_match_will_fetch(self) -> bool:
        if self._match_tab == 0:
            return True
        if self._draft_search_title.strip() != self._initial_search_title.strip():
            return True
        if set(self._draft_locked_sources) != set(self._initial_locked_sources):
            return True
        if self._draft_field_sources.get("cover", "") != self._initial_cover_source:
            return True
        if self._match_replace_cover and "cover" not in self._draft_locks:
            return True
        for src in SUPPORTED_SOURCES:
            cur = str(self._match_inputs.get(src) or "").strip()
            init = str(self._initial_source_ids.get(src) or "").strip()
            if src == "vndb" and self._vndb_was_sgdb and not cur:
                continue
            parsed_cur = parse_source_id(src, cur) if cur else ""
            if cur and not parsed_cur:
                continue
            if parsed_cur != init:
                return True
        # 解锁了一个当前没有任何来源数据可恢复的字段
        for unlocked_field in set(self._initial_locks.keys()) - set(self._draft_locks.keys()):
            if not self._field_has_source_data(unlocked_field):
                return True
        return False

    def _get_locked_sources_map(self) -> dict[str, bool]:
        locked_set = set(self._draft_locked_sources)
        return {src: (src in locked_set) for src in SUPPORTED_SOURCES}

    matchTab = Property(int, lambda self: self._match_tab, notify=matchSheetChanged)
    matchFormRevision = Property(int, lambda self: self._match_form_revision, notify=matchFormChanged)
    matchSearchTitle = Property(str, lambda self: self._draft_search_title, notify=matchSheetChanged)
    matchInputs = Property("QVariantMap", lambda self: dict(self._match_inputs), notify=matchSheetChanged)
    matchErrors = Property("QVariantMap", lambda self: dict(self._match_errors), notify=matchSheetChanged)
    matchLockedSources = Property("QVariantMap", _get_locked_sources_map, notify=matchSheetChanged)
    matchReplaceCover = Property(bool, lambda self: self._match_replace_cover, notify=matchSheetChanged)
    matchCoverLocked = Property(bool, lambda self: "cover" in self._draft_locks, notify=matchSheetChanged)
    matchWillFetch = Property(bool, _compute_match_will_fetch, notify=matchSheetChanged)
    matchHasSourceValues = Property(bool, lambda self: bool(self._detail.source_values), notify=detailChanged)
    matchFields = Property("QVariantList", _build_match_fields, notify=matchSheetChanged)
    matchSubmitError = Property(str, lambda self: self._match_submit_error, notify=matchSheetChanged)
    searchResults = Property(
        "QVariantMap",
        lambda self: {k: list(v) for k, v in self._search_results.items()},
        notify=matchSearchChanged,
    )
    searchLoading = Property("QVariantMap", lambda self: dict(self._search_loading), notify=matchSearchChanged)
    searchDone = Property("QVariantMap", lambda self: dict(self._search_done), notify=matchSearchChanged)

    @Slot()
    def openMatchSheet(self) -> None:
        ids = self._get_source_ids()
        vndb_raw = ids.get("vndb", "")
        self._vndb_was_sgdb = _is_sgdb_id(vndb_raw)
        self._match_tab = 0
        self._match_inputs = {
            "vndb": "" if self._vndb_was_sgdb else vndb_raw,
            "bangumi": ids.get("bangumi", ""),
            "ymgal": ids.get("ymgal", ""),
        }
        self._initial_source_ids = dict(self._match_inputs)
        self._draft_search_title = self._game_name
        self._initial_search_title = self._game_name
        self._draft_locks = copy.deepcopy(self._card.meta_locks) if self._card is not None else {}
        self._initial_locks = copy.deepcopy(self._draft_locks)
        self._draft_field_sources = (
            dict(self._card.meta_field_sources) if self._card is not None else {}
        )
        self._initial_cover_source = self._draft_field_sources.get("cover", "")
        self._draft_locked_sources = (
            list(self._card.meta_locked_sources) if self._card is not None else []
        )
        self._initial_locked_sources = list(self._draft_locked_sources)
        self._draft_field_errors = {}
        self._draft_raw_dates = {}
        self._draft_local_cover_src = ""
        self._draft_local_banner_src = ""
        self._match_submit_error = ""
        self._match_errors = {src: "" for src in SUPPORTED_SOURCES}
        self._match_replace_cover = False
        self._search_results = {src: [] for src in SUPPORTED_SOURCES}
        self._search_loading = {src: False for src in SUPPORTED_SOURCES}
        self._search_done = {src: False for src in SUPPORTED_SOURCES}
        self._cancel_all_searches()
        self._bump_match_form()
        self.matchSearchChanged.emit()

    @Slot()
    def closeMatchSheet(self) -> None:
        self._cancel_all_searches()
        self._draft_local_cover_src = ""
        self._draft_local_banner_src = ""
        self._draft_field_errors = {}
        self._draft_raw_dates = {}
        self._match_submit_error = ""

    @Slot(int)
    def setMatchTab(self, tab_index: int) -> None:
        next_tab = 1 if int(tab_index or 0) == 1 else 0
        if next_tab == self._match_tab:
            return
        self._match_tab = next_tab
        self.matchSheetChanged.emit()

    @Slot(str)
    def setMatchSearchTitle(self, title: str) -> None:
        val = str(title or "")
        if val == self._draft_search_title:
            return
        self._draft_search_title = val
        self.matchSheetChanged.emit()

    @Slot(str, bool)
    def setSourceLocked(self, source: str, locked: bool) -> None:
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES:
            return
        want = bool(locked)
        if want and src not in self._draft_locked_sources:
            self._draft_locked_sources.append(src)
        elif not want and src in self._draft_locked_sources:
            self._draft_locked_sources.remove(src)
        self._bump_match_form()

    @Slot(str, bool)
    def setSourceUnlinked(self, source: str, unlinked: bool) -> None:
        """勾选不关联时清空 ID 并锁定该来源；取消勾选则解锁但保持 ID 为空（自动匹配）。"""
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES:
            return
        if unlinked:
            self._match_inputs[src] = ""
            self._match_errors[src] = ""
            self._search_results[src] = []
            self._search_done[src] = False
            if src not in self._draft_locked_sources:
                self._draft_locked_sources.append(src)
        else:
            if src in self._draft_locked_sources:
                self._draft_locked_sources.remove(src)
        self._bump_match_form()
        self.matchSearchChanged.emit()

    @Slot(str, str)
    def setMatchInput(self, source: str, value: str) -> None:
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES or src in self._draft_locked_sources:
            return
        val = str(value or "")
        self._match_inputs[src] = val
        clean = val.strip()
        if not clean or parse_source_id(src, clean):
            self._match_errors[src] = ""
        else:
            self._match_errors[src] = self._tr("Not an ID or URL. Use Search to look it up by title.")
        self.matchSheetChanged.emit()

    @Slot(str)
    def clearSourceInput(self, source: str) -> None:
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES or src in self._draft_locked_sources:
            return
        self._match_inputs[src] = ""
        self._match_errors[src] = ""
        self._search_done[src] = False
        self._search_results[src] = []
        self._bump_match_form()
        self.matchSearchChanged.emit()

    def _split_names(self, field: str, text: str) -> list[str]:
        """按逗号拆分，名称自带逗号的已有条目（如 Co., Ltd.）保持完整。"""
        known: set[str] = set()
        for values in (self._detail.source_values.get(field) or {}).values():
            known.update(v.name if isinstance(v, DetailTag) else str(v) for v in values)
        if field == "tags":
            known.update(t.name for t in self._detail.tags)
        elif self._card is not None:
            known.update(self._card.developers)
        known.update(self._initial_locks.get(field) or [])
        names = sorted((n for n in known if re.search("[,，]", n)), key=len, reverse=True)
        pattern = "|".join([*(re.escape(n) for n in names), "[^,，]+"])
        return [m.strip() for m in re.findall(pattern, text) if m.strip()]

    @Slot(str, "QVariant")
    def setFieldValue(self, field: str, value: Any) -> None:
        """修改草稿字段值并自动上锁；不递增 matchFormRevision 避免输入框丢光标。"""
        key = str(field or "").strip()
        if not any(spec[0] == key for spec in _EDIT_FIELD_SPECS):
            return
        self._match_submit_error = ""
        if key == "release_date":
            self._draft_raw_dates[key] = str(value or "")
        if key in ("developers", "tags"):
            value = self._split_names(key, str(value or ""))
        ok, normalized = normalize_lock_value(key, value)
        if not ok:
            if key == "release_date":
                self._draft_field_errors[key] = self._tr(
                    "Invalid date. Use YYYY, YYYY-MM, or YYYY-MM-DD."
                )
            else:
                self._draft_field_errors[key] = self._tr("Invalid value.")
            self.matchSheetChanged.emit()
            return
        self._draft_field_errors.pop(key, None)
        if key == "release_date":
            self._draft_raw_dates.pop(key, None)
        self._draft_locks[key] = normalized
        self.matchSheetChanged.emit()

    @Slot(str, bool)
    def setFieldLocked(self, field: str, locked: bool) -> None:
        key = str(field or "").strip()
        if not any(spec[0] == key for spec in _EDIT_FIELD_SPECS):
            return
        if locked:
            if key in self._draft_field_errors:
                return
            cur_val = self._effective_field_value(key, self._make_draft_card())
            if key in ("developers", "tags"):
                cur_val = self._split_names(key, cur_val)
            ok, normalized = normalize_lock_value(key, cur_val)
            if not ok:
                if key == "release_date":
                    self._draft_field_errors[key] = self._tr(
                        "Invalid date. Use YYYY, YYYY-MM, or YYYY-MM-DD."
                    )
                else:
                    self._draft_field_errors[key] = self._tr("Invalid value.")
                self.matchSheetChanged.emit()
                return
            self._draft_field_errors.pop(key, None)
            self._draft_locks[key] = normalized
        else:
            self._draft_locks.pop(key, None)
            self._draft_field_errors.pop(key, None)
            self._draft_raw_dates.pop(key, None)
            if key == "cover":
                self._draft_local_cover_src = ""
            elif key == "banner":
                self._draft_local_banner_src = ""
        self._bump_match_form()

    @Slot(str, str)
    def setFieldSource(self, field: str, source: str) -> None:
        key = str(field or "").strip()
        if key not in SELECTABLE_SOURCE_FIELDS or key in self._draft_locks:
            return
        src = str(source or "").strip().lower()
        if not src:
            self._draft_field_sources.pop(key, None)
        elif src in SUPPORTED_SOURCES:
            self._draft_field_sources[key] = src
        self._bump_match_form()

    @Slot(str, str)
    def pickLocalImage(self, field: str, file_url: str) -> None:
        """暂存用户选择的本地封面/横幅路径并自动上锁，提交时再校验与复制。"""
        key = str(field or "").strip()
        if key not in ("cover", "banner"):
            return
        local = QUrl(str(file_url or "")).toLocalFile() or str(file_url or "").strip()
        if not local:
            return
        if not Path(local).is_file() or not QImageReader(local).canRead():
            self._draft_field_errors[key] = self._tr("Selected file is not a valid readable image.")
            self.matchSheetChanged.emit()
            return
        self._draft_field_errors.pop(key, None)
        self._match_submit_error = ""
        if key == "cover":
            self._draft_local_cover_src = local
        else:
            self._draft_local_banner_src = local
        self._draft_locks[key] = local
        self._bump_match_form()

    def _copy_local_image_to_covers(self, src_path: str, role: str) -> tuple[str, str]:
        src = Path(str(src_path or "").strip())
        if not src.is_file() or not QImageReader(str(src)).canRead():
            return "", self._tr("Selected file is not a valid readable image.")

        dest_dir = Path(self._settings.get(config.USER_CONF_COVERS_PATH, config.COVERS_DIR))
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            if src.resolve().parent == dest_dir.resolve():
                return str(src.resolve()), ""
        except OSError:
            pass

        vndb_id = parse_source_id("vndb", self._match_inputs.get("vndb", ""))
        if not vndb_id and self._card is not None:
            vndb_id = parse_source_id("vndb", self._card.vndb)
        if not vndb_id:
            safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", self._game_name).strip("_")[:24]
            digest = hashlib.sha1(self._game_name.encode("utf-8")).hexdigest()[:8]
            vndb_id = f"local-{safe_slug or 'game'}-{digest}"

        suffix = "_p" if role == "vertical" else "_horizontal"
        ext = src.suffix or ".png"
        # 过长的文件名加上前后缀会超出文件系统上限
        stem = src.stem[:60] or "image"
        candidate = dest_dir / f"{vndb_id}-{stem}{suffix}{ext}"
        counter = 1
        while candidate.exists() and not SystemUtils.are_files_identical(str(src), str(candidate)):
            candidate = dest_dir / f"{vndb_id}-{stem}_{counter}{suffix}{ext}"
            counter += 1

        if candidate.exists() and SystemUtils.are_files_identical(str(src), str(candidate)):
            return str(candidate), ""

        try:
            shutil.copy2(str(src), str(candidate))
            return str(candidate), ""
        except OSError as exc:
            logger.error("复制本地图片到封面目录失败: %s", exc)
            return "", self._tr("Failed to copy image into covers directory.")

    @Slot(bool)
    def setMatchReplaceCover(self, replace: bool) -> None:
        if "cover" in self._draft_locks:
            return
        val = bool(replace)
        if val == self._match_replace_cover:
            return
        self._match_replace_cover = val
        self.matchSheetChanged.emit()

    @Slot(str)
    def openSourceUrl(self, source: str) -> None:
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES:
            return
        raw = self._match_inputs.get(src) or self._get_source_ids().get(src, "")
        url = _format_source_url(src, raw)
        if url:
            self._url_opener(url)

    def _cancel_search(self, source: str) -> None:
        worker = self._search_workers.pop(source, None)
        if worker is not None:
            if hasattr(worker, "cancel"):
                worker.cancel()
            self._retired_workers.add(worker)
        self._search_loading[source] = False

    def _cancel_all_searches(self) -> None:
        for src in SUPPORTED_SOURCES:
            self._search_tokens[src] += 1
            self._cancel_search(src)

    @Slot(str, str)
    def startSearch(self, source: str, query: str) -> None:
        src = str(source or "").strip().lower()
        if src not in SUPPORTED_SOURCES or src in self._draft_locked_sources:
            return

        raw_input = str(self._match_inputs.get(src) or "").strip()
        provided = str(query or "").strip()
        if provided:
            term = provided
        elif raw_input and not parse_source_id(src, raw_input):
            term = raw_input
        elif self._draft_search_title.strip():
            term = self._draft_search_title.strip()
        else:
            term = self._game_name
        if not term:
            return

        self._cancel_search(src)
        self._search_tokens[src] += 1
        token = self._search_tokens[src]
        gen = self._load_gen
        self._search_loading[src] = True
        self._search_done[src] = False
        self._search_results[src] = []
        self.matchSearchChanged.emit()

        if src == "vndb":
            worker = self._vndb_search_factory(term)
            worker.results_ready.connect(
                lambda _term, res, _more, s=src, t=token, g=gen, w=worker: self._on_search_results(
                    s, t, g, w, res
                )
            )
        else:
            timeout_sec = int(
                SettingsService.read(
                    self._settings,
                    f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TIMEOUT}",
                )
            )
            worker = self._metadata_search_factory(src, term, timeout_seconds=timeout_sec)
            worker.results_ready.connect(
                lambda _term, res, s=src, t=token, g=gen, w=worker: self._on_search_results(
                    s, t, g, w, res
                )
            )

        if hasattr(worker, "finished"):
            worker.finished.connect(lambda w=worker: self._retired_workers.discard(w))
        self._search_workers[src] = worker
        worker.start()

    def _on_search_results(
        self,
        source: str,
        token: int,
        gen: int,
        worker: Any,
        raw_results: Any,
    ) -> None:
        self._retired_workers.discard(worker)
        if gen != self._load_gen or token != self._search_tokens.get(source):
            return
        if self._search_workers.get(source) is worker:
            self._search_workers.pop(source, None)
        self._search_loading[source] = False
        self._search_done[source] = True

        formatted: list[dict[str, Any]] = []
        for entry in list(raw_results or []):
            if not isinstance(entry, dict):
                continue
            item_id = str(entry.get("id") or "").strip()
            title = str(entry.get("title") or "").strip()
            cn_title = str(entry.get("cn_title") or "").strip()
            orig_title = str(entry.get("original_title") or "").strip()
            subtitle = ""
            if cn_title and cn_title != title:
                subtitle = cn_title
            elif orig_title and orig_title != title:
                subtitle = orig_title
            formatted.append({
                "id": item_id,
                "title": title or item_id,
                "subtitle": subtitle,
                "thumbUrl": _normalize_search_thumb(entry),
                "source": source,
            })
        self._search_results[source] = formatted
        self.matchSearchChanged.emit()

    @Slot(str, int)
    def selectSearchResult(self, source: str, index: int) -> None:
        src = str(source or "").strip().lower()
        if src in self._draft_locked_sources:
            return
        items = self._search_results.get(src) or []
        if index < 0 or index >= len(items):
            return
        chosen = items[index]
        self._match_inputs[src] = str(chosen.get("id") or "")
        self._match_errors[src] = ""
        self._search_results[src] = []
        self._search_done[src] = False
        self._bump_match_form()
        self.matchSearchChanged.emit()

    @Slot(result=bool)
    def submitMatch(self) -> bool:
        if not self._game_name:
            return False
        if self._draft_field_errors:
            self._match_submit_error = self._tr("Please fix invalid field values before saving.")
            self.matchSheetChanged.emit()
            return False

        has_error = False
        payload_ids: dict[str, str] = {}
        for src in SUPPORTED_SOURCES:
            raw = str(self._match_inputs.get(src) or "").strip()
            if not raw:
                self._match_errors[src] = ""
                if src == "vndb" and self._vndb_was_sgdb:
                    continue
                payload_ids[src] = ""
                continue
            parsed = parse_source_id(src, raw)
            if not parsed:
                self._match_errors[src] = self._tr("Not an ID or URL. Use Search to look it up by title.")
                has_error = True
            else:
                self._match_errors[src] = ""
                payload_ids[src] = parsed

        if has_error:
            # ID 错误只显示在来源页
            self._match_tab = 0
            self.matchSheetChanged.emit()
            return False

        locks_to_submit = dict(self._draft_locks)
        if self._draft_local_cover_src:
            copied_cover, err = self._copy_local_image_to_covers(self._draft_local_cover_src, "vertical")
            if err:
                self._draft_field_errors["cover"] = err
                self._match_submit_error = err
                self.matchSheetChanged.emit()
                return False
            locks_to_submit["cover"] = copied_cover

        if self._draft_local_banner_src:
            copied_banner, err = self._copy_local_image_to_covers(self._draft_local_banner_src, "horizontal")
            if err:
                self._draft_field_errors["banner"] = err
                self._match_submit_error = err
                self.matchSheetChanged.emit()
                return False
            locks_to_submit["banner"] = copied_banner

        will_fetch = self._compute_match_will_fetch()
        self._error_text = ""
        self._match_submit_error = ""
        if will_fetch:
            self._unmatched_warning_text = ""

        ok = self._metadata_service.apply_match(
            self._game_name,
            source_ids=payload_ids,
            search_title=self._draft_search_title.strip(),
            replace_cover=bool(self._match_replace_cover and "cover" not in locks_to_submit),
            locks=locks_to_submit,
            field_sources=dict(self._draft_field_sources),
            locked_sources=list(self._draft_locked_sources),
            fetch=will_fetch,
        )
        if ok:
            self._draft_local_cover_src = ""
            self._draft_local_banner_src = ""
            self._fetching = bool(self._metadata_service.is_fetching(self._game_name))
            self.fetchStateChanged.emit()
            # 选择了新的 VNDB/Bangumi ID 时触发单游戏记录拉取
            chosen_platform = ""
            for cand in ("bangumi", "vndb"):
                new_id = payload_ids.get(cand, "")
                old_id = self._initial_source_ids.get(cand, "")
                if new_id and new_id != old_id:
                    chosen_platform = cand
                    break
            if chosen_platform:
                self.manualMatchApplied.emit(self._game_name, chosen_platform)
        return bool(ok)

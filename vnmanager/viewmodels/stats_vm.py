import logging
from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    Property,
    Signal,
    Slot,
)

from core.config import QT_TRANSLATE_NOOP
from core.game_manager import GameManager
from core.metadata.detail_store import DetailStore
from core.timetracker.log_manager import LogManager
from services.game_metadata_service import GameMetadataService
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_TIMEFRAME_KEYS: tuple[tuple[str, str, str], ...] = (
    ("today", "Today", QT_TRANSLATE_NOOP("StatsViewModel", "Today")),
    ("last7", "Last 7 Days", QT_TRANSLATE_NOOP("StatsViewModel", "Last 7 Days")),
    ("last30", "Last 30 Days", QT_TRANSLATE_NOOP("StatsViewModel", "Last 30 Days")),
    ("year", "Current Year", QT_TRANSLATE_NOOP("StatsViewModel", "Current Year")),
    ("all", "All Time", QT_TRANSLATE_NOOP("StatsViewModel", "All Time")),
)
_KEY_TO_LOG_ARG = {key: lm_arg for key, lm_arg, _label in _TIMEFRAME_KEYS}


class StatsViewModel(QObject):
    """游玩时长统计页视图模型：承载单游戏每日柱状图与全局时间范围排行汇总。"""

    appsChanged = Signal()
    appIndexChanged = Signal()
    individualChanged = Signal()
    timeframeChanged = Signal()
    timeframeOptionsChanged = Signal()
    globalChanged = Signal()

    def __init__(
        self,
        log_manager: Optional[LogManager] = None,
        on_refresh_entries: Optional[Callable[[], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._log_manager = log_manager or LogManager()
        self._on_refresh_entries = on_refresh_entries

        self._apps: list[str] = []
        self._app_labels: list[str] = []
        self._display_by_log_key: dict[str, str] = {}
        self._app_index = -1
        self._total_text = self._format_total_text(0)
        self._daily_dates: list[datetime] = []
        self._daily_labels: list[str] = []
        self._daily_hours: list[float] = []
        self._daily_max = 1.0

        self._timeframe = "last7"
        self._summary_text = self._format_summary_text(0)
        self._global_labels: list[str] = []
        self._global_hours: list[float] = []
        self._global_tooltips: list[str] = []
        self._global_max = 1.0

        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)
        self.refresh()

    def _on_language_changed(self) -> None:
        self.timeframeOptionsChanged.emit()
        self.refresh()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("StatsViewModel", text)

    def _format_total_text(self, total_seconds: float) -> str:
        h = int(total_seconds // 3600)
        m = int((total_seconds % 3600) // 60)
        return self._tr("Total Playtime: {}h {}m").format(h, m)

    def _format_summary_text(self, total_seconds: float) -> str:
        h = int(total_seconds // 3600)
        m = int((total_seconds % 3600) // 60)
        return self._tr("Total time in period: {}h {}m").format(h, m)

    def get_apps(self) -> list[str]:
        return list(self._apps)

    apps = Property("QStringList", get_apps, notify=appsChanged)

    def get_app_labels(self) -> list[str]:
        return list(self._app_labels)

    appLabels = Property("QStringList", get_app_labels, notify=appsChanged)

    def get_app_index(self) -> int:
        return self._app_index

    appIndex = Property(int, get_app_index, notify=appIndexChanged)

    def get_total_text(self) -> str:
        return self._total_text

    totalText = Property(str, get_total_text, notify=individualChanged)

    def get_daily_labels(self) -> list[str]:
        return list(self._daily_labels)

    dailyLabels = Property("QStringList", get_daily_labels, notify=individualChanged)

    def get_daily_hours(self) -> list[float]:
        return list(self._daily_hours)

    dailyHours = Property("QVariantList", get_daily_hours, notify=individualChanged)

    def get_daily_max(self) -> float:
        return float(self._daily_max)

    dailyMax = Property(float, get_daily_max, notify=individualChanged)

    def get_has_daily_data(self) -> bool:
        return bool(self._daily_dates)

    hasDailyData = Property(bool, get_has_daily_data, notify=individualChanged)

    def get_timeframe(self) -> str:
        return self._timeframe

    timeframe = Property(str, get_timeframe, notify=timeframeChanged)

    def get_timeframe_options(self) -> list[dict[str, str]]:
        return [
            {"key": key, "label": self._tr(label)}
            for key, _lm_arg, label in _TIMEFRAME_KEYS
        ]

    timeframeOptions = Property("QVariantList", get_timeframe_options, notify=timeframeOptionsChanged)

    def get_summary_text(self) -> str:
        return self._summary_text

    summaryText = Property(str, get_summary_text, notify=globalChanged)

    def get_global_labels(self) -> list[str]:
        return list(self._global_labels)

    globalLabels = Property("QStringList", get_global_labels, notify=globalChanged)

    def get_global_hours(self) -> list[float]:
        return list(self._global_hours)

    globalHours = Property("QVariantList", get_global_hours, notify=globalChanged)

    def get_global_tooltips(self) -> list[str]:
        return list(self._global_tooltips)

    globalTooltips = Property("QStringList", get_global_tooltips, notify=globalChanged)

    def get_global_max(self) -> float:
        return float(self._global_max)

    globalMax = Property(float, get_global_max, notify=globalChanged)

    def get_has_global_data(self) -> bool:
        return bool(self._global_labels)

    hasGlobalData = Property(bool, get_has_global_data, notify=globalChanged)

    @Slot(int, result=str)
    def dailyTooltip(self, index: int) -> str:
        """返回单游戏每日柱状图指定索引的悬停提示文案。"""
        idx = int(index)
        if idx < 0 or idx >= len(self._daily_dates):
            return ""
        d = self._daily_dates[idx]
        hours = self._daily_hours[idx]
        h = int(hours)
        m = int(round((hours - h) * 60))
        return self._tr("{}\n{}h {}m").format(d.strftime("%b %d"), h, m)

    @Slot(int, result=str)
    def globalTooltip(self, index: int) -> str:
        """返回全局统计柱状图指定索引的完整标题提示文案。"""
        idx = int(index)
        if idx < 0 or idx >= len(self._global_tooltips):
            return ""
        return self._global_tooltips[idx]

    def _build_display_name_map(self) -> dict[str, str]:
        games = GameManager.list_games()
        if not games:
            return {}
        context = GameMetadataService.read_title_display_context()
        store = DetailStore()
        mapping: dict[str, str] = {}
        for card in games.values():
            display = GameMetadataService.resolve_card_display_title(
                card, context=context, detail_store=store
            )
            if not display:
                continue
            log_name = self._log_manager.get_log_name_from_path(card)
            if log_name:
                key = self._log_manager._extract_process(log_name).lower()
                if key:
                    mapping[key] = display
        return mapping

    def _format_app_label(self, raw_app: str) -> str:
        proc = self._log_manager._extract_process(raw_app)
        return self._display_by_log_key.get(proc.lower(), "") or raw_app

    @Slot()
    def refresh(self) -> None:
        """刷新应用列表并维持原选中项，同时重算单游戏、全局统计与记录列表。"""
        selected_app = ""
        if 0 <= self._app_index < len(self._apps):
            selected_app = self._log_manager._extract_process(self._apps[self._app_index])

        self._display_by_log_key = self._build_display_name_map()
        apps = list(self._log_manager.get_apps_sorted_by_latest())
        next_index = -1
        if apps:
            next_index = next(
                (
                    i
                    for i, app in enumerate(apps)
                    if self._log_manager._extract_process(app) == selected_app
                ),
                0,
            )

        self._apps = apps
        self._app_labels = [self._format_app_label(app) for app in apps]
        self.appsChanged.emit()
        self._app_index = next_index
        self.appIndexChanged.emit()

        self._update_individual()
        self._update_global()
        if self._on_refresh_entries is not None:
            self._on_refresh_entries()

    @Slot(int)
    def selectApp(self, index: int) -> None:
        idx = int(index)
        if not self._apps:
            idx = -1
        elif idx < 0 or idx >= len(self._apps):
            return
        if idx != self._app_index:
            self._app_index = idx
            self.appIndexChanged.emit()
        self._update_individual()

    @Slot(str)
    def setTimeframe(self, key: str) -> None:
        next_key = key if key in _KEY_TO_LOG_ARG else "last7"
        if next_key == self._timeframe:
            return
        self._timeframe = next_key
        self.timeframeChanged.emit()
        self._update_global()

    def _update_individual(self) -> None:
        if self._app_index < 0 or self._app_index >= len(self._apps):
            self._total_text = self._format_total_text(0)
            self._daily_dates = []
            self._daily_labels = []
            self._daily_hours = []
            self._daily_max = 1.0
            self.individualChanged.emit()
            return

        app = self._apps[self._app_index]
        total_seconds, daily_data = self._log_manager.get_stats_for_app(app)
        self._total_text = self._format_total_text(total_seconds)

        if not daily_data:
            self._daily_dates = []
            self._daily_labels = []
            self._daily_hours = []
            self._daily_max = 1.0
        else:
            sorted_dates = sorted(daily_data.keys())
            hours = [float(daily_data[d]) for d in sorted_dates]
            max_h = max(hours)
            self._daily_dates = sorted_dates
            self._daily_labels = [d.strftime("%b %d") for d in sorted_dates]
            self._daily_hours = hours
            self._daily_max = (max_h * 1.15) if max_h > 0 else 1.0
        self.individualChanged.emit()

    def _update_global(self) -> None:
        lm_timeframe = _KEY_TO_LOG_ARG.get(self._timeframe, "Last 7 Days")
        data = self._log_manager.get_global_summary(lm_timeframe)
        total_seconds = sum(item[1] for item in data)
        self._summary_text = self._format_summary_text(total_seconds)

        # QtGraphs 横向柱状图首项画在最上方，保持降序即与旧图「大的在上」一致
        top_data = list(data[:15])

        display_labels: list[str] = []
        full_titles: list[str] = []
        hours: list[float] = []

        for app, seconds, title in top_data:
            proc_key = self._log_manager._extract_process(app).lower()
            mapped = self._display_by_log_key.get(proc_key, "")
            clean_title = title.split(" — ")[0] if " — " in title else title
            if mapped:
                full_titles.append(f"{mapped}\n{clean_title}" if clean_title and clean_title != mapped else mapped)
                display_title = mapped[:22] + "..." if len(mapped) > 25 else mapped
                display_labels.append(display_title)
            else:
                full_titles.append(f"{app.upper()}\n{clean_title}")
                display_title = (
                    clean_title[:22] + "..." if len(clean_title) > 25 else clean_title
                )
                display_labels.append(f"{app.upper()} ({display_title})")
            hours.append(seconds / 3600.0)

        max_h = max(hours) if hours else 0.0
        self._global_labels = display_labels
        self._global_hours = hours
        self._global_tooltips = full_titles
        self._global_max = (max_h * 1.25) if max_h > 0 else 1.0
        self.globalChanged.emit()

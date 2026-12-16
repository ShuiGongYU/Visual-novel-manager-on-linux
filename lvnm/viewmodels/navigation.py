from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QUrl,
    Property,
    Signal,
    Slot,
)

from core.platform_profile import CURRENT_PLATFORM, Feature, PlatformProfile

logger = logging.getLogger(__name__)

_DEFAULT_QML_DIR = Path(__file__).resolve().parent.parent / "qml"

_SECTION_TITLES = {
    "library": "Library",
    "manage": "Manage",
    "settings": "Settings",
}


@dataclass(frozen=True)
class PageSpec:
    """页面注册规格。"""

    page_id: str
    title: str
    icon: str
    section: str
    qml: str | None = None
    # 仅由旧页面桥接层调用，避免在此模块引入 QtWidgets 依赖
    legacy_factory: Callable[[], Any] | None = None
    feature: Feature | None = None


class NavigationModel(QAbstractListModel):
    """按平台能力与分区过滤的导航列表模型，负责管理当前激活页面。"""

    PageIdRole = Qt.ItemDataRole.UserRole + 1
    TitleRole = Qt.ItemDataRole.UserRole + 2
    IconRole = Qt.ItemDataRole.UserRole + 3
    SectionRole = Qt.ItemDataRole.UserRole + 4
    SourceRole = Qt.ItemDataRole.UserRole + 5
    IsLegacyRole = Qt.ItemDataRole.UserRole + 6

    currentPageIdChanged = Signal()
    currentSourceChanged = Signal()
    currentIsLegacyChanged = Signal()
    currentPageChanged = Signal()
    navItemsChanged = Signal()

    def __init__(
        self,
        specs: Sequence[PageSpec],
        platform: PlatformProfile = CURRENT_PLATFORM,
        section_filter: Optional[set[str]] = None,
        parent: Optional[QObject] = None,
        *,
        bridge: Optional[Any] = None,
        qml_dir: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self._platform = platform
        self._section_filter = set(section_filter) if section_filter is not None else None
        self._bridge = bridge
        self._qml_dir = Path(qml_dir) if qml_dir is not None else _DEFAULT_QML_DIR

        self._pages: list[PageSpec] = [
            spec
            for spec in specs
            if (spec.feature is None or platform.supports(spec.feature))
            and (self._section_filter is None or spec.section in self._section_filter)
        ]
        self._by_id: dict[str, PageSpec] = {spec.page_id: spec for spec in self._pages}
        self._current_page_id: str = self._pages[0].page_id if self._pages else ""

    def set_bridge(self, bridge: Optional[Any]) -> None:
        self._bridge = bridge

    @staticmethod
    def _translate(text: str) -> str:
        return QCoreApplication.translate("Navigation", text)

    def _resolve_source(self, spec: PageSpec) -> QUrl:
        if spec.qml is not None:
            target = (self._qml_dir / spec.qml).resolve()
        else:
            target = (self._qml_dir / "pages" / "LegacyPage.qml").resolve()
        return QUrl.fromLocalFile(str(target))

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._pages)

    def roleNames(self) -> dict[int, Any]:
        return {
            self.PageIdRole: b"pageId",
            self.TitleRole: b"title",
            self.IconRole: b"icon",
            self.SectionRole: b"section",
            self.SourceRole: b"source",
            self.IsLegacyRole: b"isLegacy",
        }

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._pages):
            return None
        spec = self._pages[row]
        if role == self.PageIdRole:
            return spec.page_id
        if role in (self.TitleRole, Qt.ItemDataRole.DisplayRole):
            return self._translate(spec.title)
        if role == self.IconRole:
            return spec.icon
        if role == self.SectionRole:
            return spec.section
        if role == self.SourceRole:
            return self._resolve_source(spec)
        if role == self.IsLegacyRole:
            return spec.qml is None
        return None

    def _current_spec(self) -> Optional[PageSpec]:
        return self._by_id.get(self._current_page_id)

    def get_current_page_id(self) -> str:
        return self._current_page_id

    def set_current_page_id(self, page_id: str) -> None:
        if page_id not in self._by_id:
            logger.warning("未知或不支持的页面 ID: %r", page_id)
            return
        if page_id == self._current_page_id:
            return
        self._current_page_id = page_id
        self.currentPageIdChanged.emit()
        self.currentSourceChanged.emit()
        self.currentIsLegacyChanged.emit()
        self.currentPageChanged.emit()

    currentPageId = Property(
        str,
        get_current_page_id,
        set_current_page_id,
        notify=currentPageIdChanged,
    )

    def get_current_source(self) -> QUrl:
        spec = self._current_spec()
        if spec is None:
            return QUrl()
        return self._resolve_source(spec)

    currentSource = Property(QUrl, get_current_source, notify=currentSourceChanged)

    def get_current_is_legacy(self) -> bool:
        spec = self._current_spec()
        if spec is None:
            return False
        return spec.qml is None

    currentIsLegacy = Property(bool, get_current_is_legacy, notify=currentIsLegacyChanged)

    def get_current_title(self) -> str:
        spec = self._current_spec()
        if spec is None:
            return ""
        return self._translate(spec.title)

    currentTitle = Property(str, get_current_title, notify=currentPageChanged)

    def get_current_icon(self) -> str:
        spec = self._current_spec()
        if spec is None:
            return ""
        return spec.icon

    currentIcon = Property(str, get_current_icon, notify=currentPageChanged)

    def get_current_index(self) -> int:
        for idx, spec in enumerate(self._pages):
            if spec.page_id == self._current_page_id:
                return idx
        return -1

    currentIndex = Property(int, get_current_index, notify=currentPageChanged)

    def get_nav_rail_items(self) -> list[dict[str, str]]:
        """构造 LNavRail 所需的分组与导航项混合数组。"""
        items: list[dict[str, str]] = []
        last_section: Optional[str] = None
        for spec in self._pages:
            if spec.section != last_section:
                last_section = spec.section
                raw_section = _SECTION_TITLES.get(spec.section, spec.section.title())
                items.append({"section": self._translate(raw_section)})
            items.append(
                {
                    "pageId": spec.page_id,
                    "text": self._translate(spec.title),
                    "icon": spec.icon,
                }
            )
        return items

    navRailItems = Property("QVariantList", get_nav_rail_items, notify=navItemsChanged)

    def get_segmented_items(self) -> list[dict[str, str]]:
        """构造 LSegmented 所需的平铺导航项数组。"""
        return [
            {
                "pageId": spec.page_id,
                "text": self._translate(spec.title),
                "icon": spec.icon,
            }
            for spec in self._pages
        ]

    segmentedItems = Property("QVariantList", get_segmented_items, notify=navItemsChanged)

    def get_current_nav_rail_index(self) -> int:
        for idx, item in enumerate(self.get_nav_rail_items()):
            if item.get("pageId") == self._current_page_id:
                return idx
        return -1

    currentNavRailIndex = Property(int, get_current_nav_rail_index, notify=currentPageChanged)

    @Slot(str)
    def activate(self, page_id: str) -> None:
        spec = self._by_id.get(page_id)
        if spec is None:
            logger.warning("尝试激活未注册页面: %r", page_id)
            return
        self.set_current_page_id(page_id)
        if spec.qml is None and self._bridge is not None:
            self._bridge.open(page_id)

    @Slot()
    def retranslate(self) -> None:
        if self._pages:
            top = self.index(0, 0)
            bottom = self.index(len(self._pages) - 1, 0)
            self.dataChanged.emit(top, bottom, [self.TitleRole])
        self.navItemsChanged.emit()
        self.currentPageChanged.emit()

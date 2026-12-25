import logging
from typing import Any, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.metadata.merger import (
    METADATA_FIELDS,
    SUPPORTED_SOURCES,
    default_field_priorities,
    normalize_field_priorities,
)
from core.settings_manager import SettingsManager
from services.settings_service import SettingsService
from viewmodels.language_manager import LanguageManager

logger = logging.getLogger(__name__)

_KEY_VNDB = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_VNDB_ENABLED}"
_KEY_BANGUMI = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_ENABLED}"
_KEY_YMGAL = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_YMGAL_ENABLED}"
_KEY_TIMEOUT = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TIMEOUT}"
_KEY_TOKEN = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_TOKEN}"
_KEY_BGM_AUTO_SYNC = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BANGUMI_AUTO_SYNC_STATE}"
_KEY_PRIORITIES = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_FIELD_PRIORITIES}"
_KEY_BLUR = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_BLUR_SENSITIVE}"
_KEY_TITLE_LANGUAGE = f"{config.USER_CONF_METADATA}.{config.USER_CONF_METADATA_TITLE_LANGUAGE}"


class MetadataSettingsViewModel(QObject):
    """多数据源元数据聚合设置视图模型：源开关、超时、Bangumi Token 与字段优先级。"""

    changed = Signal()

    def __init__(
        self,
        *,
        settings: Optional[SettingsManager] = None,
        language_manager: Optional[LanguageManager] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._settings_override = settings
        self._language_manager = language_manager or LanguageManager.get_instance()
        self._language_manager.languageChanged.connect(self.changed.emit)

    @property
    def _settings(self) -> SettingsManager:
        return self._settings_override if self._settings_override is not None else SettingsManager()

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("MetadataSettingsViewModel", text)

    def _field_label(self, field: str) -> str:
        labels = {
            "name": self._tr("Name"),
            "description": self._tr("Description"),
            "cover": self._tr("Cover"),
            "rating": self._tr("Rating"),
            "release_date": self._tr("Release Date"),
            "developers": self._tr("Developers"),
            "tags": self._tr("Tags"),
        }
        return labels.get(field, field)

    def _read(self, key: str) -> Any:
        return SettingsService.read(self._settings, key)

    def _write(self, key: str, value: Any) -> None:
        SettingsService.write(self._settings, key, value)
        self.changed.emit()

    def get_vndb_enabled(self) -> bool:
        return bool(self._read(_KEY_VNDB))

    def set_vndb_enabled(self, value: bool) -> None:
        self._write(_KEY_VNDB, bool(value))

    vndbEnabled = Property(bool, get_vndb_enabled, set_vndb_enabled, notify=changed)

    def get_bangumi_enabled(self) -> bool:
        return bool(self._read(_KEY_BANGUMI))

    def set_bangumi_enabled(self, value: bool) -> None:
        self._write(_KEY_BANGUMI, bool(value))

    bangumiEnabled = Property(bool, get_bangumi_enabled, set_bangumi_enabled, notify=changed)

    def get_ymgal_enabled(self) -> bool:
        return bool(self._read(_KEY_YMGAL))

    def set_ymgal_enabled(self, value: bool) -> None:
        self._write(_KEY_YMGAL, bool(value))

    ymgalEnabled = Property(bool, get_ymgal_enabled, set_ymgal_enabled, notify=changed)

    def get_timeout_seconds(self) -> int:
        return int(self._read(_KEY_TIMEOUT))

    def set_timeout_seconds(self, value: int) -> None:
        try:
            self._write(_KEY_TIMEOUT, int(value))
        except ValueError as exc:
            logger.warning("忽略非法元数据超时设置 %r: %s", value, exc)
            self.changed.emit()

    timeoutSeconds = Property(int, get_timeout_seconds, set_timeout_seconds, notify=changed)

    def get_bangumi_token(self) -> str:
        return str(self._read(_KEY_TOKEN) or "")

    def set_bangumi_token(self, value: str) -> None:
        self._write(_KEY_TOKEN, str(value or ""))

    bangumiToken = Property(str, get_bangumi_token, set_bangumi_token, notify=changed)

    def get_bangumi_auto_sync_state(self) -> bool:
        return bool(self._read(_KEY_BGM_AUTO_SYNC))

    def set_bangumi_auto_sync_state(self, value: bool) -> None:
        self._write(_KEY_BGM_AUTO_SYNC, bool(value))

    bangumiAutoSyncState = Property(
        bool, get_bangumi_auto_sync_state, set_bangumi_auto_sync_state, notify=changed
    )

    def get_blur_sensitive_images(self) -> bool:
        return bool(self._read(_KEY_BLUR))

    def set_blur_sensitive_images(self, value: bool) -> None:
        self._write(_KEY_BLUR, bool(value))

    blurSensitiveImages = Property(
        bool, get_blur_sensitive_images, set_blur_sensitive_images, notify=changed
    )

    def get_title_language(self) -> str:
        return str(self._read(_KEY_TITLE_LANGUAGE) or config.DEFAULT_TITLE_LANGUAGE)

    def set_title_language(self, value: str) -> None:
        raw = str(value or "").strip()
        if raw not in config.TITLE_LANGUAGES:
            logger.warning("忽略非法标题语言设置 %r", value)
            self.changed.emit()
            return
        if raw == self.get_title_language():
            return
        self._write(_KEY_TITLE_LANGUAGE, raw)

    titleLanguage = Property(str, get_title_language, set_title_language, notify=changed)

    def get_title_language_options(self) -> list[dict[str, str]]:
        return [
            {"value": "follow_app", "label": self._tr("Follow App Language")},
            {"value": "zh", "label": self._tr("Chinese")},
            {"value": "ja", "label": self._tr("Japanese Original")},
            {"value": "en", "label": self._tr("English")},
        ]

    titleLanguageOptions = Property("QVariantList", get_title_language_options, notify=changed)

    def get_field_priorities(self) -> list[dict[str, Any]]:
        priorities = normalize_field_priorities(self._read(_KEY_PRIORITIES))
        return [
            {
                "field": field,
                "label": self._field_label(field),
                "order": list(priorities[field]),
            }
            for field in METADATA_FIELDS
        ]

    fieldPriorities = Property("QVariantList", get_field_priorities, notify=changed)

    @Slot(str, result=str)
    def sourceLabel(self, source: str) -> str:
        labels = {
            "vndb": "VNDB",
            "bangumi": "Bangumi",
            "ymgal": self._tr("Ymgal"),
        }
        return labels.get(str(source or "").strip().lower(), str(source))

    @Slot(str, str, int)
    def moveSourcePriority(self, field: str, source: str, delta: int) -> None:
        if field not in METADATA_FIELDS or source not in SUPPORTED_SOURCES:
            return
        priorities = normalize_field_priorities(self._read(_KEY_PRIORITIES))
        order = list(priorities[field])
        idx = order.index(source)
        target = idx + (-1 if delta < 0 else 1)
        if target < 0 or target >= len(order):
            return
        order[idx], order[target] = order[target], order[idx]
        priorities[field] = order
        self._write(_KEY_PRIORITIES, priorities)

    @Slot()
    def resetPriorities(self) -> None:
        self._write(_KEY_PRIORITIES, default_field_priorities())

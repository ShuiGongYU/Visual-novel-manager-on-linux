import logging
import math
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication

from core import config
from core.logging_manager import setup_logging
from core.metadata.merger import default_field_priorities, normalize_field_priorities
from core.pc98_manager import Pc98Manager
from core.prefix_manager import PrefixManager
from core.screenshot_storage import SCREENSHOT_LOCATIONS
from core.settings_manager import SettingsManager
from core.system_utils import SystemUtils

logger = logging.getLogger(__name__)

ZOOM_STEPS = (0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.35, 1.5, 1.75)
LOG_LEVELS = ("DEBUG", "INFO", "ERROR")
NAME_AUTOCOMPLETE_SOURCES = ("vndb", "bangumi", "ymgal", "sgdb", "none")
COVER_EXTENSIONS = ["*.jpg", "*.png", "*.JPG", "*.PNG"]
DIRECTORY_KEYS = (
    config.USER_CONF_PREFIXES_PATH,
    config.USER_CONF_WINE_RUNNERS_PATH,
    config.USER_CONF_PROTON_RUNNERS_PATH,
    config.USER_CONF_COVERS_PATH,
    config.USER_CONF_LOGS_PATH,
)
_RELOCATING_KEYS = (
    config.USER_CONF_PREFIXES_PATH,
    config.USER_CONF_WINE_RUNNERS_PATH,
    config.USER_CONF_PROTON_RUNNERS_PATH,
)


@dataclass(frozen=True)
class SettingRule:
    """单个设置键的类型、默认值与取值约束。"""

    kind: str
    default: Any = None
    minimum: int = 0
    maximum: int = 0
    choices: tuple = ()
    strip: bool = False
    # 有副作用的键只能经专用 Slot 写入
    plain: bool = True

    def default_value(self) -> Any:
        return self.default() if callable(self.default) else self.default


def _bool(default: bool = False, plain: bool = True) -> SettingRule:
    return SettingRule("bool", default, plain=plain)


def _str(default: Any = "", strip: bool = False, plain: bool = True) -> SettingRule:
    return SettingRule("str", default, strip=strip, plain=plain)


def _int(default: int, minimum: int, maximum: int) -> SettingRule:
    return SettingRule("int", default, minimum=minimum, maximum=maximum)


def _directory(default: Callable[[], str]) -> SettingRule:
    return SettingRule("str", default, plain=False)


_EMULATOR_KEYS = (
    config.USER_CONF_EMULATION_PSX_PATH,
    config.USER_CONF_EMULATION_PSX_CONFIG,
    config.USER_CONF_EMULATION_PS2_PATH,
    config.USER_CONF_EMULATION_PS2_CONFIG,
    config.USER_CONF_EMULATION_PS3_PATH,
    config.USER_CONF_EMULATION_PS3_CONFIG,
    config.USER_CONF_EMULATION_PSP_PATH,
    config.USER_CONF_EMULATION_PSP_CONFIG,
    config.USER_CONF_EMULATION_SWITCH_PATH,
    config.USER_CONF_EMULATION_SWITCH_CONFIG,
    config.USER_CONF_EMULATION_PC98_PATH,
    config.USER_CONF_EMULATION_PC98_CORE_PATH,
    config.USER_CONF_EMULATION_PC98_CONFIG,
)


def _nested(parent: str, child: str) -> str:
    return f"{parent}.{child}"


_SCHEMA: dict[str, SettingRule] = {
    config.USER_CONF_FONT_FOLDER: _str(),
    config.USER_CONF_GAMESCOPE_ENABLED: _bool(),
    config.USER_CONF_GAMESCOPE_PARAMS: _str(),
    config.USER_CONF_RT_UPSCALER_ENABLED: _bool(),
    config.USER_CONF_RT_UPSCALER_PARAMS: _str(),
    config.USER_CONF_AUTO_DPI_UTILITIES: _bool(),
    config.USER_CONF_SGDB_API_KEY: _str(),
    config.USER_CONF_NAME_AUTOCOMPLETE: SettingRule("enum", "vndb", choices=NAME_AUTOCOMPLETE_SOURCES),
    config.USER_CONF_SCREENSHOT_LOCATION: SettingRule("enum", "app", choices=SCREENSHOT_LOCATIONS),
    config.USER_CONF_LOG_TO_FILE: _bool(),
    config.USER_CONF_LOGS_WINE: _bool(True),
    config.USER_CONF_LOG_LEVEL: SettingRule("enum", "INFO", choices=LOG_LEVELS, plain=False),
    config.USER_CONF_LANGUAGE: SettingRule(
        "enum", "", choices=tuple(lang["code"] for lang in config.LANGUAGES), plain=False
    ),
    config.USER_CONF_UI_ZOOM: SettingRule("choice", 1.0, choices=ZOOM_STEPS, plain=False),
    config.USER_CONF_PREFIXES_PATH: _directory(lambda: str(config.PREFIXES_DIR)),
    config.USER_CONF_WINE_RUNNERS_PATH: _directory(lambda: str(config.WINE_RUNNERS_DIR)),
    config.USER_CONF_PROTON_RUNNERS_PATH: _directory(lambda: str(config.PROTON_RUNNERS_DIR)),
    config.USER_CONF_COVERS_PATH: _directory(lambda: str(config.COVERS_DIR)),
    config.USER_CONF_LOGS_PATH: _directory(lambda: str(config.LOG_DIR)),
    _nested(config.USER_CONF_TIMETRACKER, "timetracking"): _bool(),
    _nested(config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_AFK_TIMER): _int(0, 0, 999),
    _nested(config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_PERIODIC_SAVE): _int(3, 1, 999),
    _nested(config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_AUTOSTART): _bool(True),
    _nested(config.USER_CONF_TIMETRACKER, config.USER_CONF_TIMETRACKER_GDRIVE_SYNC): _bool(),
    _nested(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_ENABLED): _bool(),
    _nested(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_AUTO_DETECT): _bool(),
    _nested(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES): _bool(),
    _nested(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_ID): _str(
        strip=True, plain=False
    ),
    _nested(config.USER_CONF_SAVEDATA, config.USER_CONF_SAVEDATA_GDRIVE_CLIENT_SECRET): _str(
        strip=True, plain=False
    ),
    _nested(config.USER_CONF_TEXTHOOKER, "enabled"): _bool(),
    _nested(config.USER_CONF_TEXTHOOKER, "path"): _str(),
    _nested(config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PC98_USE_BUNDLED): _bool(),
    _nested(config.USER_CONF_EMULATION, config.USER_CONF_EMULATION_PC98_SYSTEM_PATH): _str(
        Pc98Manager.get_managed_system_path_default
    ),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_VNDB_ENABLED): _bool(True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_BANGUMI_ENABLED): _bool(True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_YMGAL_ENABLED): _bool(True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_BLUR_SENSITIVE): _bool(True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_TITLE_LANGUAGE): SettingRule(
        "enum", config.DEFAULT_TITLE_LANGUAGE, choices=config.TITLE_LANGUAGES
    ),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_TIMEOUT): _int(10, 1, 120),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_BANGUMI_TOKEN): _str(strip=True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_BANGUMI_AUTO_SYNC_STATE): _bool(True),
    _nested(config.USER_CONF_METADATA, config.USER_CONF_METADATA_FIELD_PRIORITIES): SettingRule(
        "priority_map", default_field_priorities
    ),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_VNDB_TOKEN): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_VNDB_USER_ID): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_VNDB_USERNAME): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_VNDB_AVATAR_PATH): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_ACCESS_TOKEN): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_REFRESH_TOKEN): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_EXPIRES_AT): _int(0, 0, 2**32),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_USER_ID): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_USERNAME): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_NICKNAME): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_AVATAR_PATH): _str(strip=True),
    _nested(config.USER_CONF_ACCOUNTS, config.USER_CONF_ACCOUNTS_BANGUMI_REAUTH_REQUIRED): _bool(False),
}
for _key in _EMULATOR_KEYS:
    _SCHEMA[_nested(config.USER_CONF_EMULATION, _key)] = _str()


class SettingsService:
    """设置键白名单校验、读写、目录迁移、日志级别与界面缩放档位规则。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("SettingsService", text)

    @staticmethod
    def has_rule(path: str) -> bool:
        return path in _SCHEMA

    @staticmethod
    def is_plain(path: str) -> bool:
        rule = _SCHEMA.get(path)
        return rule is not None and rule.plain

    @staticmethod
    def _split(path: str) -> tuple[str, Optional[str]]:
        # 一层嵌套的键用 parent.child 表示，父键本身不含点号
        parent, dot, child = path.partition(".")
        return (parent, child) if dot else (path, None)

    @staticmethod
    def validate(path: str, value: Any) -> Any:
        """校验并规整待写入值，非法时抛出带文案的 ValueError。"""
        rule = _SCHEMA.get(path)
        if rule is None:
            raise ValueError(SettingsService._tr("Unknown setting '{}'.").format(path))
        invalid = ValueError(SettingsService._tr("Invalid value for setting '{}'.").format(path))

        if rule.kind == "bool":
            if not isinstance(value, bool):
                raise invalid
            return value
        if rule.kind == "str":
            if not isinstance(value, str):
                raise invalid
            return value.strip() if rule.strip else value
        if rule.kind == "int":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise invalid
            if isinstance(value, float) and (not math.isfinite(value) or value != int(value)):
                raise invalid
            number = int(value)
            if not rule.minimum <= number <= rule.maximum:
                raise ValueError(
                    SettingsService._tr("Value for setting '{path}' must be between {low} and {high}.").format(
                        path=path, low=rule.minimum, high=rule.maximum
                    )
                )
            return number
        if rule.kind == "enum":
            if not isinstance(value, str) or value not in rule.choices:
                raise invalid
            return value
        if rule.kind == "choice":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise invalid
            for step in rule.choices:
                if math.isclose(float(value), step, abs_tol=1e-9):
                    return step
            raise invalid
        if rule.kind == "priority_map":
            if not isinstance(value, dict):
                raise invalid
            return normalize_field_priorities(value)
        raise invalid

    @staticmethod
    def read(settings: SettingsManager, path: str) -> Any:
        """读取设置值，缺失或类型非法时回退到默认值。"""
        rule = _SCHEMA.get(path)
        if rule is None:
            raise ValueError(SettingsService._tr("Unknown setting '{}'.").format(path))
        parent, child = SettingsService._split(path)
        raw = settings.get(parent, None)
        if child is not None:
            raw = raw.get(child, None) if isinstance(raw, dict) else None
        if raw is None:
            return rule.default_value()
        try:
            if path == config.USER_CONF_LOG_LEVEL and isinstance(raw, str):
                raw = raw.upper()
            return SettingsService.validate(path, raw)
        except ValueError:
            logger.warning("设置 %s 的存储值 %r 非法，回退到默认值", path, raw)
            return rule.default_value()

    @staticmethod
    def write(settings: SettingsManager, path: str, value: Any) -> Any:
        """校验后写入设置并落盘，返回规整后的值。"""
        normalized = SettingsService.validate(path, value)
        parent, child = SettingsService._split(path)
        if child is None:
            settings.set(parent, normalized)
            return normalized
        current = settings.get(parent, {})
        updated = dict(current) if isinstance(current, dict) else {}
        updated[child] = normalized
        settings.set(parent, updated)
        return normalized

    @staticmethod
    def move_directory(key: str, old_path: str, new_path: str, move_files: bool) -> str:
        """切换目录设置，按需迁移旧目录内容；返回迁移失败文案，空串表示成功。"""
        if key not in DIRECTORY_KEYS:
            raise ValueError(SettingsService._tr("Unknown setting '{}'.").format(key))
        new_path = str(new_path or "").strip()
        old_path = str(old_path or "").strip()
        if not new_path:
            raise ValueError(SettingsService._tr("Folder path cannot be empty."))

        error = ""
        if move_files and old_path and new_path != old_path:
            moved = SystemUtils.move_directory_contents(old_path, new_path)
            if not moved:
                error = SettingsService._tr("Failed to move some files. Check logs.")
            elif key in _RELOCATING_KEYS:
                try:
                    PrefixManager.relocate_metadata_paths(old_path, new_path)
                except Exception as exc:
                    logger.error("更新 prefix 元数据路径失败: %s", exc, exc_info=True)
                    error = SettingsService._tr("Failed to update prefix metadata paths: {}").format(exc)

        SettingsManager().set(key, new_path)
        return error

    @staticmethod
    def delete_covers(folder: str) -> None:
        """删除封面目录下所有 jpg / png 文件。"""
        folder = str(folder or "").strip()
        if not folder:
            raise ValueError(SettingsService._tr("No covers folder is currently set."))
        SystemUtils.delete_covers_in_folder(folder, COVER_EXTENSIONS)

    @staticmethod
    def apply_log_level(level: str) -> str:
        """写入日志级别并立即重建日志处理器。"""
        normalized = SettingsService.validate(config.USER_CONF_LOG_LEVEL, str(level or "").upper())
        SettingsManager().set(config.USER_CONF_LOG_LEVEL, normalized)
        config.LOG_LEVEL = normalized
        setup_logging(normalized)
        return normalized

    @staticmethod
    def ui_scale_factor(settings: SettingsManager) -> float:
        """读取界面缩放并钳到固定档位，非法值回退 1.0。"""
        raw = settings.get(config.USER_CONF_UI_ZOOM, 1.0)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
            return 1.0
        return min(ZOOM_STEPS, key=lambda step: abs(step - float(raw)))

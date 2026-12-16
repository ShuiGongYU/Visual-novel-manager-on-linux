import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuickControls2 import QQuickStyle

from core.settings_manager import SettingsManager
from viewmodels.icon_provider import IconImageProvider
from viewmodels.theme_controller import ThemeController

logger = logging.getLogger(__name__)

QML_DIR = Path(__file__).resolve().parent / "qml"


def _log_qml_warnings(warnings) -> None:
    for warning in warnings:
        logger.warning("QML 警告: %s", warning.toString())


def create_qml_engine(
    app: QCoreApplication,
    settings: Optional[SettingsManager] = None,
    persist_theme: bool = True,
) -> QQmlApplicationEngine:
    """创建并配置 QML 引擎，注册主题控制器与图标提供器。"""
    QQuickStyle.setStyle("Basic")

    # 须在构造 QQmlApplicationEngine 之前注册单例类型，避免影响内置 QML 模块元类型
    theme_controller = ThemeController(
        settings=settings,
        persist=persist_theme,
        parent=app,
    )
    qmlRegisterSingletonInstance(
        ThemeController,
        "lvnm.app",
        1,
        0,
        "ThemeController",
        theme_controller,
    )

    engine = QQmlApplicationEngine(app)
    engine.addImportPath(str(QML_DIR))
    engine.warnings.connect(_log_qml_warnings)
    engine.addImageProvider("icon", IconImageProvider())
    engine._theme_controller = theme_controller  # type: ignore[attr-defined]
    return engine

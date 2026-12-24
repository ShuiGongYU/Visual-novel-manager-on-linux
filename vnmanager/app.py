import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle

from core.settings_manager import SettingsManager
from viewmodels.icon_provider import IconImageProvider
from viewmodels.language_manager import LanguageManager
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
    singletons: Optional[dict[str, QObject]] = None,
) -> tuple[QQmlApplicationEngine, ThemeController]:
    """创建并配置 QML 引擎，返回 (engine, theme_controller)。"""
    QQuickStyle.setStyle("Basic")
    # 默认的距离场字形缓存只增不减，中日文每个字每种字重都常驻显存，可累积到 GB 级
    QQuickWindow.setTextRenderType(QQuickWindow.TextRenderType.NativeTextRendering)

    # 须在构造 QQmlApplicationEngine 之前注册单例类型，避免影响内置 QML 模块元类型
    theme_controller = ThemeController(
        settings=settings,
        persist=persist_theme,
    )
    qmlRegisterSingletonInstance(
        ThemeController,
        "vnmanager.app",
        1,
        0,
        "ThemeController",
        theme_controller,
    )

    if singletons and isinstance(singletons.get("Language"), LanguageManager):
        language_manager = singletons["Language"]
    else:
        language_manager = LanguageManager.get_instance(app)
    if not singletons or "Language" not in singletons:
        qmlRegisterSingletonInstance(
            LanguageManager,
            "vnmanager.app",
            1,
            0,
            "Language",
            language_manager,
        )

    if singletons:
        for name, obj in singletons.items():
            qmlRegisterSingletonInstance(type(obj), "vnmanager.app", 1, 0, name, obj)

    # 挂到 engine 下而非 app 下，避免 app 析构时先销毁单例对象引发 disconnect 空指针警告
    engine = QQmlApplicationEngine()
    theme_controller.setParent(engine)
    if singletons:
        for obj in singletons.values():
            if obj is not language_manager and obj.parent() is None:
                obj.setParent(engine)
    engine.addImportPath(str(QML_DIR))
    engine.warnings.connect(_log_qml_warnings)
    engine.addImageProvider("icon", IconImageProvider())
    language_manager.register_engine(engine)
    return engine, theme_controller

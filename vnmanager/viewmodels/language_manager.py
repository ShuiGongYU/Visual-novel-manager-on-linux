import logging
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QLibraryInfo,
    QLocale,
    QObject,
    QTranslator,
    Signal,
    Slot,
)

from core import config

logger = logging.getLogger(__name__)

_SUPPORTED_CODES = {lang["code"] for lang in config.LANGUAGES}


class LanguageManager(QObject):
    """全局语言管理器：加载应用与 Qt 中文翻译、刷新已登记 QML 引擎并广播切换信号。"""

    codeChanged = Signal()
    languagesChanged = Signal()
    languageChanged = Signal()

    _instance: Optional["LanguageManager"] = None

    @classmethod
    def get_instance(cls, app: Optional[QCoreApplication] = None) -> "LanguageManager":
        if cls._instance is None:
            cls._instance = cls(app=app, parent=app)
        elif app is not None and cls._instance._app is None:
            cls._instance._app = app
            if cls._instance.parent() is None:
                cls._instance.setParent(app)
        return cls._instance

    def __init__(
        self,
        *,
        app: Optional[QCoreApplication] = None,
        locale_dir: Optional[Path | str] = None,
        qt_translations_dir: Optional[Path | str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._locale_dir = Path(locale_dir) if locale_dir is not None else config.LOCALE_DIR
        self._qt_translations_dir = (
            Path(qt_translations_dir)
            if qt_translations_dir is not None
            else Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
        )
        self._code = ""
        self._resolved_code = QLocale().name()
        self._app_translator: Optional[QTranslator] = None
        self._qt_translator: Optional[QTranslator] = None
        self._engines: list[Any] = []

    def get_code(self) -> str:
        return self._code

    code = Property(str, get_code, notify=codeChanged)

    def get_resolved_code(self) -> str:
        """返回实际生效的语言代码（空设置时解析为系统区域）。"""
        return self._resolved_code

    resolvedCode = Property(str, get_resolved_code, notify=codeChanged)

    def locale(self) -> QLocale:
        """返回界面实际显示语言的区域设置；没有译文的系统语言按英文处理。"""
        return QLocale(self._resolved_code if self._app_translator is not None else "en")

    def get_languages(self) -> list[dict[str, str]]:
        return [
            {
                "code": lang["code"],
                "name": QCoreApplication.translate("Config", lang["name"])
                if lang["code"] == ""
                else lang["name"],
            }
            for lang in config.LANGUAGES
        ]

    languages = Property("QVariantList", get_languages, notify=languagesChanged)

    def register_engine(self, engine: Any) -> None:
        if engine is None or engine in self._engines:
            return
        self._engines.append(engine)
        engines = self._engines
        # 通过列表引用清理，避免引擎析构时回调访问已失效对象
        engine.destroyed.connect(
            lambda _obj=None, eng=engine, lst=engines: lst.remove(eng) if eng in lst else None
        )

    def _uninstall_translators(self, app: Optional[QCoreApplication]) -> None:
        for attr in ("_app_translator", "_qt_translator"):
            tr = getattr(self, attr)
            if tr is not None and app is not None:
                app.removeTranslator(tr)
            setattr(self, attr, None)

    @Slot(str)
    def apply(self, code: str = "") -> None:
        """卸载旧翻译并按语言代码或系统区域加载译文，随后刷新全部已登记引擎。"""
        normalized = str(code or "")
        if normalized not in _SUPPORTED_CODES:
            normalized = ""

        code_changed = normalized != self._code
        self._code = normalized
        self._resolved_code = normalized if normalized else QLocale().name()

        app = self._app or QCoreApplication.instance()
        self._uninstall_translators(app)

        if normalized != "en" and app is not None:
            locale = QLocale(normalized) if normalized else QLocale()
            app_tr = QTranslator(self)
            if app_tr.load(locale, "vnmanager", "_", str(self._locale_dir)):
                app.installTranslator(app_tr)
                self._app_translator = app_tr

            qt_tr = QTranslator(self)
            if self._qt_translations_dir.is_dir() and qt_tr.load(
                locale, "qtbase", "_", str(self._qt_translations_dir)
            ):
                app.installTranslator(qt_tr)
                self._qt_translator = qt_tr

        for engine in list(self._engines):
            try:
                engine.retranslate()
            except RuntimeError:
                if engine in self._engines:
                    self._engines.remove(engine)

        if code_changed:
            self.codeChanged.emit()
        self.languagesChanged.emit()
        self.languageChanged.emit()

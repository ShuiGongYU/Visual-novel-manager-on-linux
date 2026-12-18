from typing import Any, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot

from services.game_import_service import GameImportService
from viewmodels.console_vm import ConsoleSession
from viewmodels.language_manager import LanguageManager
from viewmodels.name_suggestions import NameSuggestionProvider


class ImportViewModel(QObject):
    """游戏导入对话框视图模型，读取导出 JSON 并在控制台队列中完成安装与注册。"""

    openedChanged = Signal()
    nameChanged = Signal()
    pathChanged = Signal()
    vndbChanged = Signal()
    rowsChanged = Signal()
    errorTextChanged = Signal()

    errorOccurred = Signal(str, str)
    importFinished = Signal()

    def __init__(
        self,
        *,
        console: Optional[ConsoleSession] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._console = console
        self._opened = False
        self._game_data: dict[str, Any] = {}
        self._prefix_data: dict[str, Any] = {}
        self._name = ""
        self._path = ""
        self._vndb = ""
        self._game_rows: list[dict[str, str]] = []
        self._prefix_rows: list[dict[str, str]] = []
        self._error_text = ""

        self._name_suggestions = NameSuggestionProvider(source="vndb", parent=self)
        LanguageManager.get_instance().languageChanged.connect(self._on_language_changed)

    def _on_language_changed(self) -> None:
        if self._opened:
            self._rebuild_readonly_rows()

    def set_console(self, console: Optional[ConsoleSession]) -> None:
        self._console = console

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("ImportViewModel", text)

    def get_opened(self) -> bool:
        return self._opened

    def _set_opened(self, value: bool) -> None:
        val = bool(value)
        if val == self._opened:
            return
        self._opened = val
        self.openedChanged.emit()

    opened = Property(bool, get_opened, notify=openedChanged)

    def get_name(self) -> str:
        return self._name

    def set_name(self, value: str) -> None:
        val = value or ""
        if val == self._name:
            return
        self._name = val
        self.nameChanged.emit()

    name = Property(str, get_name, set_name, notify=nameChanged)

    def get_path(self) -> str:
        return self._path

    def set_path(self, value: str) -> None:
        val = value or ""
        if val == self._path:
            return
        self._path = val
        self.pathChanged.emit()

    path = Property(str, get_path, set_path, notify=pathChanged)

    def get_vndb(self) -> str:
        return self._vndb

    def set_vndb(self, value: str) -> None:
        val = value or ""
        if val == self._vndb:
            return
        self._vndb = val
        self.vndbChanged.emit()

    vndb = Property(str, get_vndb, set_vndb, notify=vndbChanged)

    def get_name_suggestions(self) -> NameSuggestionProvider:
        return self._name_suggestions

    nameSuggestions = Property(QObject, get_name_suggestions, constant=True)

    def get_game_rows(self) -> list[dict[str, str]]:
        return list(self._game_rows)

    gameRows = Property("QVariantList", get_game_rows, notify=rowsChanged)

    def get_prefix_rows(self) -> list[dict[str, str]]:
        return list(self._prefix_rows)

    prefixRows = Property("QVariantList", get_prefix_rows, notify=rowsChanged)

    def get_error_text(self) -> str:
        return self._error_text

    def _set_error_text(self, text: str) -> None:
        val = text or ""
        if val == self._error_text:
            return
        self._error_text = val
        self.errorTextChanged.emit()

    errorText = Property(str, get_error_text, notify=errorTextChanged)

    @Slot(str, result=bool)
    def openFile(self, file_url: str) -> bool:
        """读取导出 JSON 并填充导入信息，解析失败时报错而非弹出空白窗。"""
        local = QUrl(file_url).toLocalFile() or (file_url or "")
        loaded = GameImportService.load(local)
        if loaded is None:
            self.errorOccurred.emit(
                self._tr("Import Game"),
                self._tr("Failed to read import file."),
            )
            return False

        self._game_data = dict(loaded.get("game") or {})
        self._prefix_data = dict(loaded.get("prefix") or {})
        self._name_suggestions.clear()
        self._set_error_text("")

        self.set_name(str(self._game_data.get("name", "") or ""))
        self.set_path(str(self._game_data.get("path", "") or ""))
        self.set_vndb(str(self._game_data.get("vndb", "") or ""))
        self._rebuild_readonly_rows()
        self._set_opened(True)
        return True

    def _rebuild_readonly_rows(self) -> None:
        g = self._game_data
        p = self._prefix_data

        g_rows: list[dict[str, str]] = [
            {"label": self._tr("Last Updated Date"), "value": str(g.get("update_date", "") or "")}
        ]
        umu_id = str(g.get("umu-gameid", "umu-default") or "umu-default")
        umu_store = str(g.get("umu-store", "none") or "none")
        if umu_id != "umu-default":
            g_rows.append({"label": self._tr("UMU Game ID"), "value": umu_id})
        if umu_store != "none":
            g_rows.append({"label": self._tr("UMU Store"), "value": umu_store})

        envvars = g.get("envvar") or {}
        env_text = "\n".join(f"{k}={v}" for k, v in envvars.items()) if envvars else self._tr("None")
        g_rows.append({"label": self._tr("Env Vars"), "value": env_text})

        gamescope = g.get("gamescope") or {}
        gs_val = (
            str(gamescope.get("parameters", ""))
            if gamescope.get("enabled") == "true"
            else self._tr("Disabled")
        )
        g_rows.append({"label": self._tr("Gamescope"), "value": gs_val})

        dlloverrides = g.get("dlloverride") or {}
        if dlloverrides:
            g_rows.append(
                {
                    "label": self._tr("DLL Overrides"),
                    "value": "  ".join(f"{k}={v}" for k, v in dlloverrides.items()),
                }
            )

        yes_no = lambda flag: self._tr("Yes") if flag else self._tr("No")
        p_rows: list[dict[str, str]] = [
            {"label": self._tr("Prefix Name"), "value": str(p.get("name", "") or "")},
            {"label": self._tr("Runner"), "value": str(p.get("runner", "") or "")},
            {"label": self._tr("Type"), "value": str(p.get("type", "") or "")},
        ]
        codecs = str(p.get("codecs", "") or "")
        if codecs:
            p_rows.append({"label": self._tr("Codecs"), "value": codecs})
        winetricks = str(p.get("winetricks", "") or "")
        if winetricks:
            p_rows.append({"label": self._tr("Winetricks"), "value": winetricks})
        p_rows.extend(
            [
                {"label": self._tr("Fonts"), "value": yes_no(p.get("fonts", False))},
                {"label": self._tr("DPI"), "value": yes_no(p.get("dpi", False))},
                {"label": self._tr("Wayland Driver"), "value": yes_no(p.get("wayland", False))},
                {"label": self._tr("32 bit prefix"), "value": yes_no(p.get("threetwop", False))},
            ]
        )

        self._game_rows = g_rows
        self._prefix_rows = p_rows
        self.rowsChanged.emit()

    @Slot(str)
    def setPathFromUrl(self, file_url: str) -> None:
        local = QUrl(file_url).toLocalFile() or (file_url or "")
        if local:
            self.set_path(local)

    @Slot(int)
    def applySuggestion(self, index: int) -> None:
        results = self._name_suggestions.get_results()
        if index < 0 or index >= len(results):
            return
        vn_data = results[index].get("data") or {}
        title = str(vn_data.get("title") or results[index].get("title") or "")
        vndb_id = str(vn_data.get("id") or results[index].get("id") or "")
        self.set_name(title)
        if vndb_id:
            self.set_vndb(vndb_id)
        self._name_suggestions.clear()

    @Slot()
    def close(self) -> None:
        self._name_suggestions.clear()
        self._set_error_text("")
        self._set_opened(False)

    @Slot()
    def startImport(self) -> None:
        """校验表单、登记环境变量并在 ConsoleSession 中启动导入任务。"""
        err = GameImportService.validate(self._name, self._path)
        if err:
            self._set_error_text(err)
            return
        self._set_error_text("")

        clean_name = self._name.strip()
        game_data = dict(self._game_data)
        game_data["name"] = clean_name
        game_data["path"] = self._path.strip()
        game_data["vndb"] = self._vndb.strip()

        if self._console is None:
            return

        queue = self._console.begin(self._tr("Importing: {name}").format(name=clean_name))
        task_err = GameImportService.build_tasks(queue, game_data, self._prefix_data)
        if task_err:
            self._console.cancelAndHide()
            self.errorOccurred.emit(self._tr("Import Game"), task_err)
            return

        GameImportService.register_env_vars(game_data, self._prefix_data)

        def _on_console_finished(succeeded: bool) -> None:
            try:
                self._console.finished.disconnect(_on_console_finished)
            except (RuntimeError, TypeError):
                pass
            if succeeded:
                self.close()
                self.importFinished.emit()

        self._console.finished.connect(_on_console_finished)
        self._console.start()

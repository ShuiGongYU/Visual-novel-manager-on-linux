from typing import Any, Optional

from PySide6.QtCore import Property, QCoreApplication, QObject, Signal, Slot

from core import config
from core.settings_manager import SettingsManager


class EnvVarManagerModel(QObject):
    """全局环境变量管理表格视图模型，提供筛选、增删、上下移与持久化保存规则。"""

    rowsChanged = Signal()
    rowStatesChanged = Signal()
    filterTextChanged = Signal()
    selectedIndexChanged = Signal()
    openedChanged = Signal()
    ownerChanged = Signal()
    committed = Signal(list, dict)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._filter_text = ""
        self._selected_index = -1
        self._opened = False
        self._owner = ""
        self.rowsChanged.connect(self.rowStatesChanged)

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("EnvVarManagerModel", text)

    def get_opened(self) -> bool:
        return self._opened

    def _set_opened(self, opened: bool) -> None:
        val = bool(opened)
        if val == self._opened:
            return
        self._opened = val
        self.openedChanged.emit()

    opened = Property(bool, get_opened, notify=openedChanged)

    def get_owner(self) -> str:
        return self._owner

    # 多个窗口各挂一份面板时，按发起方决定由哪一份打开
    owner = Property(str, get_owner, notify=ownerChanged)

    def get_rows(self) -> list[dict[str, Any]]:
        return list(self._rows)

    rows = Property("QVariantList", get_rows, notify=rowsChanged)

    def get_row_states(self) -> dict[str, dict[str, Any]]:
        return {str(index): row for index, row in enumerate(self._rows)}

    # 以行号为键；单行取值变化时只通知它，避免列表重建
    rowStates = Property("QVariantMap", get_row_states, notify=rowStatesChanged)

    def get_filter_text(self) -> str:
        return self._filter_text

    def set_filter_text(self, value: str) -> None:
        text = value or ""
        if text == self._filter_text:
            return
        self._filter_text = text
        self._recompute_visibility()
        self._set_selected_index(-1)
        self.filterTextChanged.emit()
        self.rowsChanged.emit()

    filterText = Property(str, get_filter_text, set_filter_text, notify=filterTextChanged)

    def get_selected_index(self) -> int:
        return self._selected_index

    def set_selected_index(self, index: int) -> None:
        self._set_selected_index(index)

    def _set_selected_index(self, index: int) -> None:
        next_idx = int(index)
        if next_idx < -1 or next_idx >= len(self._rows):
            next_idx = -1
        if next_idx == self._selected_index:
            return
        self._selected_index = next_idx
        self.selectedIndexChanged.emit()

    selectedIndex = Property(
        int, get_selected_index, set_selected_index, notify=selectedIndexChanged
    )

    def get_can_move_up(self) -> bool:
        return not self._filter_text.strip() and 0 < self._selected_index < len(self._rows)

    def get_can_move_down(self) -> bool:
        return not self._filter_text.strip() and 0 <= self._selected_index < len(self._rows) - 1

    canMoveUp = Property(bool, get_can_move_up, notify=selectedIndexChanged)
    canMoveDown = Property(bool, get_can_move_down, notify=selectedIndexChanged)

    def _row_matches_filter(self, row: dict[str, Any], query: str) -> bool:
        if not query:
            return True
        name = str(row.get("name", "")).casefold()
        key = str(row.get("key", "")).casefold()
        return query in name or query in key

    def _recompute_visibility(self) -> None:
        query = self._filter_text.strip().casefold()
        for row in self._rows:
            row["visible"] = self._row_matches_filter(row, query)

    @Slot()
    def open(self) -> None:
        """从全局设置加载环境变量列表并打开编辑面板。"""
        self.openFor("")

    @Slot(str)
    def openFor(self, owner: str) -> None:
        """以指定发起方打开编辑面板，空串表示主窗口。"""
        if self._owner != owner:
            self._owner = owner
            self.ownerChanged.emit()
        user_settings = SettingsManager()
        env_vars = user_settings.get(config.USER_CONF_ENV_VARIABLE_LIST, config.ENV_VARIABLES)
        global_env = user_settings.get(config.USER_CONF_GLOBAL_VARIABLES, {})

        loaded: list[dict[str, Any]] = []
        for var in env_vars:
            req = str(var.get("req") or "")
            var_id = str(var.get("id") or "")
            loaded.append(
                {
                    "name": str(var.get("name", var_id)),
                    "key": str(var.get("key", "")),
                    "value": str(var.get("value", "")),
                    "req": req if req in ("proton", "wine") else "both",
                    "global": bool(global_env.get(var_id, False)),
                    "visible": True,
                }
            )
        self._rows = loaded
        self._filter_text = ""
        self._selected_index = -1
        self.filterTextChanged.emit()
        self.selectedIndexChanged.emit()
        self.rowsChanged.emit()
        self._set_opened(True)

    @Slot()
    def close(self) -> None:
        self._set_opened(False)

    @Slot()
    def addRow(self) -> None:
        if self._filter_text:
            self._filter_text = ""
            self.filterTextChanged.emit()
        self._recompute_visibility()
        self._rows.append(
            {
                "name": self._tr("New Variable"),
                "key": "KEY",
                "value": "1",
                "req": "both",
                "global": False,
                "visible": True,
            }
        )
        self._selected_index = len(self._rows) - 1
        self.rowsChanged.emit()
        self.selectedIndexChanged.emit()

    @Slot()
    def removeSelected(self) -> None:
        if not (0 <= self._selected_index < len(self._rows)):
            return
        del self._rows[self._selected_index]
        if not self._rows:
            self._selected_index = -1
        elif self._selected_index >= len(self._rows):
            self._selected_index = len(self._rows) - 1
        self.rowsChanged.emit()
        self.selectedIndexChanged.emit()

    @Slot()
    def moveUp(self) -> None:
        if not self.get_can_move_up():
            return
        idx = self._selected_index
        self._rows[idx - 1], self._rows[idx] = self._rows[idx], self._rows[idx - 1]
        self._selected_index = idx - 1
        self.rowsChanged.emit()
        self.selectedIndexChanged.emit()

    @Slot()
    def moveDown(self) -> None:
        if not self.get_can_move_down():
            return
        idx = self._selected_index
        self._rows[idx + 1], self._rows[idx] = self._rows[idx], self._rows[idx + 1]
        self._selected_index = idx + 1
        self.rowsChanged.emit()
        self.selectedIndexChanged.emit()

    @Slot(int, str, "QVariant")
    def setField(self, index: int, field: str, value: Any) -> None:
        if not (0 <= index < len(self._rows)) or field not in (
            "name",
            "key",
            "value",
            "req",
            "global",
        ):
            return
        row = self._rows[index]
        if field == "global":
            next_val: Any = bool(value)
        elif field == "req":
            req_str = str(value or "both")
            next_val = req_str if req_str in ("proton", "wine") else "both"
        else:
            next_val = str(value if value is not None else "")
        if row.get(field) == next_val:
            return
        row[field] = next_val
        if field in ("name", "key"):
            query = self._filter_text.strip().casefold()
            row["visible"] = self._row_matches_filter(row, query)
            self.rowsChanged.emit()
        else:
            self.rowStatesChanged.emit()

    def save(self) -> tuple[list[dict[str, Any]], dict[str, bool]]:
        """按旧 get_vars 规则生成环境变量定义表与全局勾选状态。"""
        new_vars: list[dict[str, Any]] = []
        global_vars: dict[str, bool] = {}

        for row in self._rows:
            name = str(row.get("name", "")).strip()
            key = str(row.get("key", "")).strip()
            value = str(row.get("value", "")).strip()
            req_text = str(row.get("req", "both") or "both")
            is_global = bool(row.get("global", False))

            if key and value:
                safe_id = name.lower().replace(" ", "_") if name else key.lower()
                var_dict: dict[str, Any] = {
                    "id": safe_id,
                    "name": name,
                    "key": key,
                    "value": value,
                }
                if req_text and req_text != "both":
                    var_dict["req"] = req_text
                new_vars.append(var_dict)
                global_vars[safe_id] = is_global

        return new_vars, global_vars

    @Slot()
    def accept(self) -> None:
        """提交编辑结果、写入全局设置并关闭面板。"""
        new_vars, global_vars = self.save()
        user_settings = SettingsManager()
        user_settings.set(config.USER_CONF_ENV_VARIABLE_LIST, new_vars)
        user_settings.set(config.USER_CONF_GLOBAL_VARIABLES, global_vars)
        self._set_opened(False)
        self.committed.emit(new_vars, global_vars)

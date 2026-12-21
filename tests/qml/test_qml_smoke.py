from pathlib import Path

import pytest
from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class _SmokeTableModel(QAbstractTableModel):
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 2

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 2

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return f"Col {section}"
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        return f"{index.row()},{index.column()}"


_COMPONENT_SNIPPETS = [
    ("LIcon", 'LIcon { name: "play" }'),
    ("LGlass", 'LGlass { width: 120; height: 80; level: "regular" }'),
    ("LButton", 'LButton { text: "确定"; variant: "prominent" }'),
    ("LIconButton", 'LIconButton { iconName: "search"; tooltipText: "搜索" }'),
    ("LTextField", 'LTextField { leadingIcon: "search"; placeholderText: "搜索" }'),
    ("LSwitch", 'LSwitch { text: "开关"; checked: true }'),
    ("LSegmented", 'LSegmented { model: ["A", "B", "C"]; currentIndex: 1 }'),
    ("LSlider", "LSlider { from: 0; to: 100; value: 50 }"),
    ("LProgressBar", "LProgressBar { value: 0.5 }"),
    ("LCard", 'LCard { Text { text: "卡片" } }'),
    ("LPanel", 'LPanel { Text { text: "面板" } }'),
    ("LDrawer", 'LDrawer { title: "检查器" }'),
    ("LDialog", 'LDialog { title: "警告框" }'),
    (
        "LNavRail",
        'LNavRail { model: [{ section: "基础" }, { text: "游戏", icon: "play" }, { text: "设置", icon: "settings" }] }',
    ),
    ("LBadge", 'LBadge { text: "99"; variant: "accent"; numeric: true }'),
    ("LToolTip", 'LToolTip { text: "提示" }'),
    ("LScrollBar", "LScrollBar {}"),
    ("CrossFade", "CrossFade { currentIndex: 0; Item {} Item {} }"),
    ("LMenu", 'LMenu { LMenuItem { text: "启动" } }'),
    ("LMenuItem", 'LMenuItem { text: "启动"; iconName: "play"; shortcutText: "Return" }'),
    ("LMenuSeparator", "LMenuSeparator {}"),
    ("LComboBox", 'LComboBox { model: ["Wine 9.0", "Proton-GE"] }'),
    ("LCheckBox", 'LCheckBox { text: "启用"; checked: true }'),
    ("LSpinBox", 'LSpinBox { from: 0; to: 60; value: 15; suffix: "分钟" }'),
    ("LSheet", 'LSheet { title: "新建配置" }'),
    ("LFormSection", 'LFormSection { title: "常规"; LFormRow { label: "项" } }'),
    ("LFormRow", 'LFormRow { label: "标签"; description: "说明"; navigable: true }'),
    ("LListRow", 'LListRow { iconName: "cpu"; title: "Proton"; subtitle: "9.0" }'),
    ("LTable", "LTable {}"),
    ("LToast", "LToast {}"),
    ("LTextArea", 'LTextArea { mono: true; readOnly: true; text: "log" }'),
    ("LDock", 'LDock { currentId: "lib"; model: [{ id: "lib", title: "库", icon: "gamepad-2" }, { id: "set", title: "设置", icon: "settings" }] }'),
    ("LPopover", "LPopover {}"),
    ("LSlideToConfirm", 'LSlideToConfirm { text: "右滑确认" }'),
    ("LDateReel", 'LDateReel { mode: "range" }'),
    ("LSweepTransition", "LSweepTransition {}"),
    ("LCoverBackdrop", "LCoverBackdrop {}"),
]


@pytest.mark.parametrize("name,snippet", _COMPONENT_SNIPPETS, ids=[x[0] for x in _COMPONENT_SNIPPETS])
def test_load_component_no_warnings(qml_engine, qml_create, name, snippet):
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        qml_create(f"import QtQuick\nimport components 1.0\n{snippet}\n")
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_load_gallery_all_sections_no_warnings(qapp, qml_engine):
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    window = None
    try:
        table_model = _SmokeTableModel(qml_engine)
        qml_engine.rootContext().setContextProperty("galleryIconNames", ["play", "settings", "clock"])
        qml_engine.rootContext().setContextProperty("galleryTableModel", table_model)
        gallery_qml = _REPO_ROOT / "tools" / "gallery" / "Gallery.qml"
        qml_engine.load(QUrl.fromLocalFile(str(gallery_qml)))

        roots = qml_engine.rootObjects()
        assert len(roots) >= 1
        window = roots[-1]

        for idx in range(11):
            window.setProperty("currentSection", idx)
            qapp.processEvents()

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
        if window is not None:
            if isinstance(window, QQuickWindow):
                window.close()
            window.deleteLater()
            qapp.processEvents()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()


def test_qtquick_dialogs_load_with_qguiapplication(qapp, qml_engine, qml_create):
    assert isinstance(qapp, QGuiApplication)
    warnings = []
    conn = qml_engine.warnings.connect(lambda w: warnings.extend(w))
    try:
        obj = qml_create(
            "import QtQuick\n"
            "import QtQuick.Dialogs\n"
            "Item {\n"
            "    FileDialog { id: fd }\n"
            "    FolderDialog { id: fld }\n"
            "}\n"
        )
        assert obj is not None
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)

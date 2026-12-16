from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QUrl
from PySide6.QtQuick import QQuickWindow


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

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
        qml_engine.rootContext().setContextProperty("galleryIconNames", ["play", "settings", "clock"])
        gallery_qml = _REPO_ROOT / "tools" / "gallery" / "Gallery.qml"
        qml_engine.load(QUrl.fromLocalFile(str(gallery_qml)))

        roots = qml_engine.rootObjects()
        assert len(roots) >= 1
        window = roots[-1]

        for idx in range(9):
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

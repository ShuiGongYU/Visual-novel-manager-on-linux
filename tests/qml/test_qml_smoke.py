from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlComponent


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_load_licon_no_warnings(qml_engine):
    warnings = []
    qml_engine.warnings.connect(lambda w: warnings.extend(w))

    comp = QQmlComponent(qml_engine)
    comp.setData(
        b'import QtQuick\nimport components 1.0\nLIcon { name: "play" }\n',
        "",
    )
    assert comp.errors() == []
    obj = comp.create()
    assert obj is not None
    assert warnings == []


def test_load_gallery_no_warnings(qml_engine):
    warnings = []
    qml_engine.warnings.connect(lambda w: warnings.extend(w))

    qml_engine.rootContext().setContextProperty("galleryIconNames", ["play", "settings", "clock"])
    gallery_qml = _REPO_ROOT / "tools" / "gallery" / "Gallery.qml"
    qml_engine.load(QUrl.fromLocalFile(str(gallery_qml)))

    assert len(qml_engine.rootObjects()) == 1
    assert warnings == []

import pytest
from PySide6.QtQml import qmlClearTypeRegistrations
from PySide6.QtQuick import QQuickWindow

from app import create_qml_engine


@pytest.fixture
def qml_engine(qapp):
    """为每个 QML 测试提供独立引擎并在结束后彻底销毁，防止跨引擎类型表冲突。"""
    qmlClearTypeRegistrations()
    engine = create_qml_engine(qapp, persist_theme=False)
    yield engine
    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            obj.close()
        obj.deleteLater()
    qapp.processEvents()
    engine.setParent(None)
    engine.deleteLater()
    qapp.processEvents()

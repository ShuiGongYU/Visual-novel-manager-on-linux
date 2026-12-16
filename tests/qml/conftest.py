import pytest
from PySide6.QtCore import QEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickWindow

from app import create_qml_engine
from core import config


@pytest.fixture(scope="session")
def _qml_session(qapp):
    """会话级 QML 引擎与主题控制器，避免跨测试重复清理类型注册表。"""
    engine, theme_ctrl = create_qml_engine(qapp, persist_theme=False)
    yield engine, theme_ctrl
    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            obj.close()
        obj.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    engine.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


@pytest.fixture(scope="session")
def qml_engine(_qml_session):
    return _qml_session[0]


@pytest.fixture(scope="session")
def qml_theme_controller(_qml_session):
    return _qml_session[1]


@pytest.fixture(autouse=True)
def reset_qml_theme(qml_theme_controller):
    """每条 QML 测试结束后恢复主题控制器默认值。"""
    yield
    qml_theme_controller.set_mode(config.DEFAULT_THEME_MODE)
    qml_theme_controller.set_accent(config.DEFAULT_THEME_ACCENT)
    qml_theme_controller.set_reduce_motion(config.DEFAULT_REDUCE_MOTION)


@pytest.fixture
def qml_create(qapp, qml_engine):
    """创建 QML 对象并在测试结束后按序关闭窗口与销毁对象。"""
    created = []

    def _create(qml_code: str):
        comp = QQmlComponent(qml_engine)
        comp.setData(qml_code.encode("utf-8"), "")
        assert comp.errors() == []
        obj = comp.create()
        assert obj is not None
        created.append((comp, obj))
        return obj

    yield _create

    for comp, obj in reversed(created):
        if isinstance(obj, QQuickWindow):
            obj.close()
        obj.deleteLater()
        comp.deleteLater()
    qapp.processEvents()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()

import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

_APP_DIR = Path(__file__).resolve().parents[2] / "vnmanager"

_SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
import launcher

app = QGuiApplication([])
engine = QQmlApplicationEngine(app)
engine.load(QUrl.fromLocalFile(sys.argv[2]))
window = engine.rootObjects()[0]
poll = QTimer()
poll.timeout.connect(lambda: app.quit() if window.property("loaded") else None)
poll.start(20)
QTimer.singleShot(5000, lambda: app.exit(3))
code = app.exec()
launcher.destroy_qml_engines(app)
sys.exit(code)
"""


def test_process_exits_after_async_image_loaded(tmp_path):
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0)
    assert image.save(str(tmp_path / "cover.png"))
    qml = tmp_path / "Main.qml"
    qml.write_text(
        "import QtQuick\n"
        "Window {\n"
        "    property bool loaded: img.status === Image.Ready\n"
        "    visible: true\n"
        '    Image { id: img; asynchronous: true; source: "cover.png" }\n'
        "}\n",
        encoding="utf-8",
    )

    try:
        result = subprocess.run(
            [sys.executable, "-c", _SCRIPT, str(_APP_DIR), str(qml)],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("加载过异步图片后进程未能退出")

    assert result.returncode == 0, result.stderr

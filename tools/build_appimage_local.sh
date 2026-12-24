#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON="${PYTHON:-$ROOT_DIR/venv/bin/python}"
LRELEASE="${LRELEASE:-$ROOT_DIR/venv/bin/pyside6-lrelease}"
OUT_DIR="${OUT_DIR:-$ROOT_DIR/build}"
DIST_DIR="$OUT_DIR/dist"
WORK_DIR="$OUT_DIR/work"
APPDIR="$OUT_DIR/VN-Manager.AppDir"

if [ "${1:-}" = "--clean" ]; then
    rm -rf "$OUT_DIR"
    exit 0
fi

if [ ! -x "$PYTHON" ]; then
    PYTHON="python3"
fi
if [ ! -x "$LRELEASE" ]; then
    if command -v pyside6-lrelease >/dev/null 2>&1; then
        LRELEASE="pyside6-lrelease"
    elif command -v lrelease6 >/dev/null 2>&1; then
        LRELEASE="lrelease6"
    else
        LRELEASE="lrelease"
    fi
fi

"$LRELEASE" vnmanager/locale/vnmanager_zh_CN.ts -qm vnmanager/locale/vnmanager_zh_CN.qm
PYTHON="$PYTHON" bash tools/stamp_bangumi_creds.sh

rm -rf "$WORK_DIR" "$DIST_DIR" "$APPDIR"
mkdir -p "$APPDIR/usr/bin/tools" "$APPDIR/usr/share/applications"

PYSIDE_QML_DIR="$("$PYTHON" -c 'from pathlib import Path; import PySide6; print(Path(PySide6.__file__).resolve().parent / "Qt" / "qml")')"

EXTRA_HIDDEN_IMPORTS=()
if [ -f "$ROOT_DIR/vnmanager/core/accounts/bangumi_app_creds.py" ]; then
    EXTRA_HIDDEN_IMPORTS+=(--hidden-import core.accounts.bangumi_app_creds)
fi

"$PYTHON" -m PyInstaller --noconfirm --windowed \
    --distpath "$DIST_DIR" \
    --workpath "$WORK_DIR" \
    --specpath "$OUT_DIR" \
    --paths . \
    --paths vnmanager \
    --add-data "$ROOT_DIR/vnmanager/qml:qml" \
    --add-data "$ROOT_DIR/vnmanager/vn_winestuff:vn_winestuff" \
    --add-data "$ROOT_DIR/vnmanager/assets:assets" \
    --add-data "$ROOT_DIR/vnmanager/locale:locale" \
    --hidden-import PySide6.QtGraphs \
    "${EXTRA_HIDDEN_IMPORTS[@]}" \
    --exclude-module PySide6.QtWidgets \
    --exclude-module PySide6.QtWebEngineCore \
    --exclude-module PySide6.QtWebEngineQuick \
    --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtMultimedia \
    --exclude-module PySide6.QtMultimediaWidgets \
    --exclude-module PySide6.Qt3DCore \
    --exclude-module PySide6.Qt3DRender \
    --exclude-module PySide6.Qt3DInput \
    --exclude-module PySide6.Qt3DLogic \
    --exclude-module PySide6.Qt3DAnimation \
    --exclude-module PySide6.Qt3DExtras \
    --exclude-module PySide6.QtPdf \
    --exclude-module PySide6.QtPdfWidgets \
    --exclude-module PySide6.QtDesigner \
    --exclude-module PySide6.QtHelp \
    --exclude-module PySide6.QtBluetooth \
    --exclude-module PySide6.QtNfc \
    --exclude-module PySide6.QtSensors \
    --exclude-module PySide6.QtSerialPort \
    --exclude-module PySide6.QtPositioning \
    --exclude-module PySide6.QtLocation \
    --exclude-module PySide6.QtSql \
    --exclude-module PySide6.QtTest \
    --exclude-module PySide6.QtCharts \
    --name vn-manager vnmanager/launcher.py

cp -a "$DIST_DIR/vn-manager/." "$APPDIR/usr/bin/"

INTERNAL="$APPDIR/usr/bin/_internal"
test -f "$INTERNAL/assets/gnome_extension/install.sh"
test -f "$INTERNAL/assets/gnome_extension/vnmanager-window-tracker@vnmanager/metadata.json"
test -f "$INTERNAL/assets/gnome_extension/vnmanager-window-tracker@vnmanager/extension.js"
test -f "$INTERNAL/qml/Main.qml"
test -f "$INTERNAL/qml/components/shaders/liquid_glass.frag.qsb"
test -f "$INTERNAL/qml/theme/fonts/Inter[opsz,wght].ttf"
test -f "$INTERNAL/qml/theme/fonts/JetBrainsMono[wght].ttf"
test -f "$INTERNAL/locale/vnmanager_zh_CN.qm"
test -d "$INTERNAL/PySide6/Qt/qml/QtQuick"
test -d "$INTERNAL/PySide6/Qt/qml/QtQuick/Controls/Basic"
test -d "$INTERNAL/PySide6/Qt/qml/QtQuick/Dialogs"
test -d "$INTERNAL/PySide6/Qt/qml/QtQuick/Effects"
test -d "$INTERNAL/PySide6/Qt/qml/QtQuick/Layouts"
test -d "$INTERNAL/PySide6/Qt/qml/QtGraphs"

rm -rf "$INTERNAL/googleapiclient/discovery_cache/documents"
rm -f "$INTERNAL/libreadline.so"*
rm -f "$INTERNAL/libtinfo.so"*
rm -f "$INTERNAL/libcrypto.so.3"
rm -f "$INTERNAL/libssl.so.3"
rm -f "$INTERNAL/libzstd.so"*

# 剔除 PyInstaller 经 QtQml 钩子连带收入但主程序未使用的重型 Qt 模块
QT_DIR="$INTERNAL/PySide6/Qt"
rm -rf "$QT_DIR/qml"/{QtWebEngine,QtWebView,QtWebChannel,QtWebSockets,QtCharts,QtDataVisualization,Qt3D,QtMultimedia,QtTest,QtLocation,QtPositioning,QtSensors,QtTextToSpeech,QtScxml,QtRemoteObjects}
rm -rf "$QT_DIR/qml/QtQuick"/{Pdf,VirtualKeyboard}
rm -f "$QT_DIR/plugins/imageformats/libqpdf.so"
rm -f "$QT_DIR/lib"/libQt6{WebEngine*,WebView*,WebChannel*,WebSockets*,Charts*,DataVisualization*,3D*,Multimedia*,Pdf*,Test*,Location*,Positioning*,Sensors*,TextToSpeech*,VirtualKeyboard*,Widgets*}*

for size in 512 256 128 64 48 32; do
    install -Dm644 "packaging/icons/${size}.png" \
        "$APPDIR/usr/share/icons/hicolor/${size}x${size}/apps/io.github.shuigongyu.vnmanager.png"
done
cp "packaging/icons/256.png" "$APPDIR/io.github.shuigongyu.vnmanager.png"
ln -sf io.github.shuigongyu.vnmanager.png "$APPDIR/.DirIcon"
install -Dm644 flatpak/io.github.shuigongyu.vnmanager.desktop \
    "$APPDIR/io.github.shuigongyu.vnmanager.desktop"
install -Dm644 flatpak/io.github.shuigongyu.vnmanager.desktop \
    "$APPDIR/usr/share/applications/io.github.shuigongyu.vnmanager.desktop"

echo "AppImage 主程序本地构建完成: $DIST_DIR/vn-manager/vn-manager"
du -sh "$DIST_DIR/vn-manager" "$APPDIR"

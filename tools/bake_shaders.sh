#!/usr/bin/env bash
# 烘焙 QML GLSL 着色器为跨后端 Qt6 .qsb 文件
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
QSB_BIN="${QSB_BIN:-$(command -v qsb || echo /usr/lib/qt6/bin/qsb)}"

if [ ! -x "$QSB_BIN" ]; then
    echo "错误：未找到 Qt6 qsb 编译器（可通过 QSB_BIN 指定路径）" >&2
    exit 1
fi

SHADER_DIR="$ROOT_DIR/vnmanager/qml/components/shaders"
for src in "$SHADER_DIR"/*.frag; do
    [ -f "$src" ] || continue
    out="${src}.qsb"
    echo "Baking $(basename "$src") -> $(basename "$out")"
    "$QSB_BIN" --glsl "100 es,120,150" --hlsl 50 --msl 12 -o "$out" "$src"
done

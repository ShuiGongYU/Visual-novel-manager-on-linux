#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

LUPDATE="pyside6-lupdate"
LRELEASE="pyside6-lrelease"
if [ -x "$ROOT_DIR/venv/bin/pyside6-lupdate" ]; then
    LUPDATE="$ROOT_DIR/venv/bin/pyside6-lupdate"
fi
if [ -x "$ROOT_DIR/venv/bin/pyside6-lrelease" ]; then
    LRELEASE="$ROOT_DIR/venv/bin/pyside6-lrelease"
fi

mkdir -p "$ROOT_DIR/lvnm/locale"
shopt -s globstar nullglob
"$LUPDATE" -no-obsolete -tr-function-alias tr+=_tr \
    lvnm/**/*.py lvnm/qml/**/*.qml \
    -ts lvnm/locale/lvnm_zh_CN.ts
"$LRELEASE" lvnm/locale/lvnm_zh_CN.ts -qm lvnm/locale/lvnm_zh_CN.qm

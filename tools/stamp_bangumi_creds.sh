#!/usr/bin/env bash
# 构建前把 Bangumi 应用凭据写入生成模块；缺失时跳过，不影响构建
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target_file="${1:-$repo_root/vnmanager/core/accounts/bangumi_app_creds.py}"
client_id="${VNMANAGER_BANGUMI_CLIENT_ID:-}"
client_secret="${VNMANAGER_BANGUMI_CLIENT_SECRET:-}"

if [[ -z "$client_id" || -z "$client_secret" ]]; then
    echo "Bangumi OAuth credentials not set; skipping injection (web sign-in disabled)."
    exit 0
fi

python_bin="${PYTHON:-python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
    python_bin="python"
fi

TARGET_FILE="$target_file" "$python_bin" - <<'PY'
import json
import os
from pathlib import Path

target = Path(os.environ["TARGET_FILE"])
target.parent.mkdir(parents=True, exist_ok=True)
cid = os.environ["VNMANAGER_BANGUMI_CLIENT_ID"]
csec = os.environ["VNMANAGER_BANGUMI_CLIENT_SECRET"]
content = (
    "# 构建时生成，切勿提交到仓库\n"
    f"BANGUMI_CLIENT_ID = {json.dumps(cid, ensure_ascii=False)}\n"
    f"BANGUMI_CLIENT_SECRET = {json.dumps(csec, ensure_ascii=False)}\n"
)
target.write_text(content, encoding="utf-8")
os.chmod(target, 0o644)
PY

echo "Bangumi OAuth credentials injected into $target_file"

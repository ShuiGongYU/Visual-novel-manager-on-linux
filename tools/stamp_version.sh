#!/usr/bin/env bash
# 构建前把发布标签写入 config.VERSION
set -euo pipefail

tag="${1:-}"
if [[ ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[0-9]+)?$ ]]; then
    echo "error: invalid release tag '$tag' (expected vX.Y.Z or vX.Y.Z-(alpha|beta|rc).N)" >&2
    exit 1
fi

config_file="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/vnmanager/core/config.py"
if ! grep -q "^VERSION = " "$config_file"; then
    echo "error: VERSION line not found in $config_file" >&2
    exit 1
fi

sed -i "s/^VERSION = .*/VERSION = '$tag'/" "$config_file"
grep -qx "VERSION = '$tag'" "$config_file"
echo "VERSION set to $tag"

from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPT = _REPO_ROOT / "tools" / "stamp_bangumi_creds.sh"


def test_stamp_bangumi_creds_skips_when_missing(tmp_path):
    target = tmp_path / "bangumi_app_creds.py"
    env = {k: v for k, v in os.environ.items() if not k.startswith("VNMANAGER_BANGUMI_")}
    proc = subprocess.run(
        ["bash", str(_SCRIPT), str(target)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert not target.exists()
    assert "skipping" in proc.stdout.lower()


def test_stamp_bangumi_creds_escapes_and_hides_secrets(tmp_path):
    target = tmp_path / "bangumi_app_creds.py"
    cid = 'bgm"id\\1'
    csec = "sec'ret\"with\nnewline\\and$var"
    env = dict(os.environ)
    env["VNMANAGER_BANGUMI_CLIENT_ID"] = cid
    env["VNMANAGER_BANGUMI_CLIENT_SECRET"] = csec

    proc = subprocess.run(
        ["bash", str(_SCRIPT), str(target)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert cid not in proc.stdout
    assert csec not in proc.stdout
    assert cid not in proc.stderr
    assert csec not in proc.stderr

    tree = ast.parse(target.read_text(encoding="utf-8"))
    ns: dict[str, str] = {}
    exec(compile(tree, str(target), "exec"), ns)
    assert ns["BANGUMI_CLIENT_ID"] == cid
    assert ns["BANGUMI_CLIENT_SECRET"] == csec
    assert (target.stat().st_mode & 0o777) == 0o644

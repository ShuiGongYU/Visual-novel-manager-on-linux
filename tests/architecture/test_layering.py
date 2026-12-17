import ast
import subprocess
import sys
from pathlib import Path


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_LVNM_DIR = _REPO_ROOT / "lvnm"


def _collect_forbidden_imports_in_file(py_file: Path, forbidden_prefixes: tuple[str, ...]) -> list[str]:
    violations = []
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue

        for name in names:
            for prefix in forbidden_prefixes:
                if name == prefix or name.startswith(prefix + "."):
                    rel = py_file.relative_to(_REPO_ROOT)
                    violations.append(f"{rel}:{node.lineno} imports {name}")
    return violations


def _collect_forbidden_imports(root_dir: Path, forbidden_prefixes: tuple[str, ...]) -> list[str]:
    violations = []
    for py_file in sorted(root_dir.rglob("*.py")):
        violations.extend(_collect_forbidden_imports_in_file(py_file, forbidden_prefixes))
    return violations


def test_core_imports_without_qt_or_upper_layers(tmp_path):
    script = """
import importlib
import pkgutil
import sys

FORBIDDEN = ("PySide6", "shiboken6", "services", "ui")

class _ForbiddenFinder:
    def find_spec(self, fullname, path, target=None):
        top = fullname.split(".", 1)[0]
        if top in FORBIDDEN:
            raise ImportError(f"Blocked import: {fullname}")
        return None

sys.meta_path.insert(0, _ForbiddenFinder())

import core
for mod in pkgutil.walk_packages(core.__path__, "core."):
    importlib.import_module(mod.name)

for extra in ("core.model.game_card", "core.model.prefix"):
    importlib.import_module(extra)
"""
    env = {"HOME": str(tmp_path), "PATH": ""}
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(_LVNM_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, f"core 隔离导入失败:\n{result.stderr}"


def test_core_static_no_forbidden_imports():
    violations = _collect_forbidden_imports(
        _LVNM_DIR / "core",
        ("PySide6", "shiboken6", "services", "ui"),
    )
    assert violations == [], f"core 存在禁止导入: {violations}"


def test_services_static_no_ui_or_widgets_imports():
    violations = _collect_forbidden_imports(
        _LVNM_DIR / "services",
        ("ui", "PySide6.QtWidgets"),
    )
    assert violations == [], f"services 存在禁止导入: {violations}"


def test_viewmodels_static_no_ui_or_widgets_imports():
    violations = _collect_forbidden_imports(
        _LVNM_DIR / "viewmodels",
        ("ui", "PySide6.QtWidgets"),
    )
    assert violations == [], f"viewmodels 存在禁止导入: {violations}"


def test_no_widgets_or_ui_imports_outside_launcher():
    violations = []
    for py_file in sorted(_LVNM_DIR.rglob("*.py")):
        if py_file == _LVNM_DIR / "launcher.py":
            continue
        violations.extend(_collect_forbidden_imports_in_file(py_file, ("ui", "PySide6.QtWidgets")))
    assert violations == [], f"launcher.py 之外存在禁止导入 QtWidgets/ui: {violations}"

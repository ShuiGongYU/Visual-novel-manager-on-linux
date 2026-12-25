import ast
from pathlib import Path


_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_APP_DIR = _REPO_ROOT / "vnmanager"
_ROOT_LOG_METHODS = frozenset({"debug", "info", "warning", "error", "exception", "critical", "log"})


def test_no_direct_root_logger_calls():
    violations: list[str] = []
    for py_file in sorted(_APP_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr in _ROOT_LOG_METHODS
                and isinstance(func.value, ast.Name)
                and func.value.id == "logging"
            ):
                rel = py_file.relative_to(_REPO_ROOT)
                violations.append(f"{rel}:{node.lineno} calls logging.{func.attr}()")
    assert violations == [], f"发现直接调用根 logger:\n" + "\n".join(violations)

import ast
import re
import xml.etree.ElementTree as ET
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_APP_DIR = _REPO_ROOT / "vnmanager"
_TS_PATH = _APP_DIR / "locale" / "vnmanager_zh_CN.ts"

_PCT_RE = re.compile(r"%\d+")
_BRACE_RE = re.compile(r"\{[^{}]*\}")


def _extract_placeholders(text: str) -> tuple[list[str], list[str]]:
    return sorted(_PCT_RE.findall(text)), sorted(_BRACE_RE.findall(text))


def test_zh_cn_translations_complete_and_placeholders_match():
    assert _TS_PATH.is_file(), f"缺少翻译源文件: {_TS_PATH}"
    tree = ET.parse(_TS_PATH)
    root = tree.getroot()

    unfinished = []
    empty_sources = []
    mismatches = []
    total = 0

    for ctx in root.findall("context"):
        ctx_name = ctx.findtext("name") or ""
        if not ctx_name or ctx_name in ("cls", "Navigation"):
            unfinished.append(f"异常上下文: {ctx_name!r}")
        for msg in ctx.findall("message"):
            total += 1
            src_el = msg.find("source")
            tr_el = msg.find("translation")
            src = (src_el.text or "") if src_el is not None else ""
            tr = (tr_el.text or "") if tr_el is not None else ""
            if not src:
                empty_sources.append(ctx_name)
            if tr_el is None or tr_el.attrib.get("type") == "unfinished" or not tr:
                unfinished.append(f"{ctx_name}: {src!r}")
                continue
            if _extract_placeholders(src) != _extract_placeholders(tr):
                mismatches.append(f"{ctx_name}: {src!r} -> {tr!r}")

    assert total > 0
    assert empty_sources == []
    assert unfinished == [], f"存在未完成译文或异常上下文: {unfinished}"
    assert mismatches == [], f"占位符不匹配: {mismatches}"


def _translate_context_arg(func_node: ast.FunctionDef) -> list[str]:
    contexts: list[str] = []
    for node in ast.walk(func_node):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "translate"
            and isinstance(func.value, ast.Name)
            and func.value.id == "QCoreApplication"
            and node.args
        ):
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                contexts.append(first.value)
            else:
                contexts.append("<dynamic>")
    return contexts


def test_python_tr_helpers_match_enclosing_class():
    violations: list[str] = []

    for py_file in sorted(_APP_DIR.rglob("*.py")):
        rel = py_file.relative_to(_REPO_ROOT)
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))

        def _visit(body: list[ast.stmt], current_class: str | None) -> None:
            for stmt in body:
                if isinstance(stmt, ast.ClassDef):
                    _visit(stmt.body, stmt.name)
                elif isinstance(stmt, ast.FunctionDef):
                    if stmt.name == "_tr":
                        if current_class is None:
                            violations.append(f"{rel}:{stmt.lineno} 模块级定义 _tr")
                        else:
                            ctxs = _translate_context_arg(stmt)
                            for ctx in ctxs:
                                if ctx != current_class:
                                    violations.append(
                                        f"{rel}:{stmt.lineno} _tr 上下文 {ctx!r} 与类 {current_class!r} 不一致"
                                    )
                    # 检查方法内不要通过 cls._tr 调用（lupdate 会提取上下文 "cls"）
                    for inner in ast.walk(stmt):
                        if (
                            isinstance(inner, ast.Call)
                            and isinstance(inner.func, ast.Attribute)
                            and inner.func.attr == "_tr"
                            and isinstance(inner.func.value, ast.Name)
                            and inner.func.value.id == "cls"
                        ):
                            violations.append(f"{rel}:{inner.lineno} 禁止使用 cls._tr")

        _visit(tree.body, None)

    assert violations == [], f"Python _tr 上下文规范违规: {violations}"

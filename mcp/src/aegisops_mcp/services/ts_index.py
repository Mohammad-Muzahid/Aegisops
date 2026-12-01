"""JavaScript and TypeScript symbols with Tree-sitter.

Purpose:
    Functions, classes, methods and arrow functions assigned to constants, plus import sources, for JS/TS
    files. Used for symbol search and repository overviews. (Call graphs and impact analysis are Python-only
    for now; this is stated in the tool output.)
"""

from pathlib import Path
from typing import Any

import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

from aegisops_mcp.core.sandbox import walk

_LANGS = {
    ".js": Language(tsjs.language()),
    ".jsx": Language(tsjs.language()),
    ".mjs": Language(tsjs.language()),
    ".ts": Language(tsts.language_typescript()),
    ".tsx": Language(tsts.language_tsx()),
}
_DECL = {"function_declaration": "function", "class_declaration": "class", "method_definition": "method"}


def _name(node: Node) -> str | None:
    child = node.child_by_field_name("name")
    return child.text.decode() if child is not None and child.text else None


def _walk(node: Node, rel: str, out: list[dict[str, Any]], imports: list[str]) -> None:
    kind = _DECL.get(node.type)
    if kind and (name := _name(node)):
        out.append({"name": name, "kind": kind, "file": rel, "line": node.start_point[0] + 1})
    elif node.type == "variable_declarator":
        value = node.child_by_field_name("value")
        if value is not None and value.type in ("arrow_function", "function_expression") and (name := _name(node)):
            out.append({"name": name, "kind": "function", "file": rel, "line": node.start_point[0] + 1})
    elif node.type == "import_statement":
        source = node.child_by_field_name("source")
        if source is not None and source.text:
            imports.append(source.text.decode().strip("'\""))
    for child in node.children:
        _walk(child, rel, out, imports)


def index_js(root: Path, max_files: int, max_bytes: int) -> dict[str, Any]:
    symbols: list[dict[str, Any]] = []
    imports: dict[str, list[str]] = {}
    for path in walk(root, max_files, tuple(_LANGS)):
        if path.stat().st_size > max_bytes:
            continue
        rel = str(path.relative_to(root))
        tree = Parser(_LANGS[path.suffix]).parse(path.read_bytes())
        found: list[str] = []
        _walk(tree.root_node, rel, symbols, found)
        if found:
            imports[rel] = found
    return {"symbols": symbols, "imports": imports}

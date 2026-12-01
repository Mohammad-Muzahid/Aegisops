"""Code intelligence tools: symbols, call graph, import graph, architecture, impact analysis."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_repo
from aegisops_mcp.services import graphs
from aegisops_mcp.services.cache import analysis
from aegisops_mcp.services.ts_index import index_js


def register(mcp: MCPServer) -> None:
    def _symbol_search_sync(repo: str, name: str) -> dict[str, Any]:
        """Functions, classes and methods named `name` (Python via AST; JavaScript/TypeScript via Tree-sitter)."""
        s = get_settings()
        root = resolve_repo(repo, s)
        a = analysis(root, s)
        py = [
            {"name": x.qualname, "kind": x.kind, "file": x.file, "line": x.line, "route": x.route}
            for x in a.index.find(name)
        ]
        js = [
            x for x in index_js(root, s.max_files, s.max_file_bytes)["symbols"] if x["name"] == name.rsplit(".", 1)[-1]
        ]
        return {"python": py, "javascript_typescript": js[: s.max_results]}

    @mcp.tool(annotations=annotations("symbol_search", Permission.READ_ONLY, "Find symbols"))
    async def symbol_search(repo: str, name: str) -> dict[str, Any]:
        """Functions, classes and methods named `name` (Python via AST; JavaScript/TypeScript via Tree-sitter)."""
        return await asyncio.to_thread(_symbol_search_sync, repo=repo, name=name)

    def _impact_analysis_sync(repo: str, symbol: str) -> dict[str, Any]:
        """What could break if `symbol` changes: callers, endpoints, modules, tests, security, validation steps."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return graphs.impact(a.index, a.graphs, symbol)

    @mcp.tool(annotations=annotations("impact_analysis", Permission.ANALYSIS, "What could break"))
    async def impact_analysis(repo: str, symbol: str) -> dict[str, Any]:
        """What could break if `symbol` changes: callers, endpoints, modules, tests, security, validation steps."""
        return await asyncio.to_thread(_impact_analysis_sync, repo=repo, symbol=symbol)

    def _call_graph_sync(repo: str, focus: str | None = None, depth: int = 2) -> dict[str, Any]:
        """Python call graph (nodes and edges), whole or around `focus` (a qualified function name)."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        target = a.index.find(focus)[0].qualname if focus and a.index.find(focus) else focus
        return graphs.graph_json(a.graphs.calls, target, max(1, min(depth, 5)))

    @mcp.tool(annotations=annotations("call_graph", Permission.ANALYSIS, "Call graph"))
    async def call_graph(repo: str, focus: str | None = None, depth: int = 2) -> dict[str, Any]:
        """Python call graph (nodes and edges), whole or around `focus` (a qualified function name)."""
        return await asyncio.to_thread(_call_graph_sync, repo=repo, focus=focus, depth=depth)

    def _import_graph_sync(repo: str, focus: str | None = None, depth: int = 2) -> dict[str, Any]:
        """Python module import graph, whole or around one module."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return graphs.graph_json(a.graphs.imports, focus, max(1, min(depth, 5)))

    @mcp.tool(annotations=annotations("import_graph", Permission.ANALYSIS, "Import graph"))
    async def import_graph(repo: str, focus: str | None = None, depth: int = 2) -> dict[str, Any]:
        """Python module import graph, whole or around one module."""
        return await asyncio.to_thread(_import_graph_sync, repo=repo, focus=focus, depth=depth)

    def _architecture_sync(repo: str) -> dict[str, Any]:
        """Packages, most depended-on modules, import cycles and HTTP endpoints of a Python codebase."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return {**graphs.architecture(a.index, a.graphs), "parse_errors": a.index.parse_errors[:20]}

    @mcp.tool(annotations=annotations("architecture", Permission.ANALYSIS, "Architecture overview"))
    async def architecture(repo: str) -> dict[str, Any]:
        """Packages, most depended-on modules, import cycles and HTTP endpoints of a Python codebase."""
        return await asyncio.to_thread(_architecture_sync, repo=repo)

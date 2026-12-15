"""Code intelligence tools: symbols, call graph, import graph, architecture, impact analysis."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_repo
from aegisops_mcp.services import graphs
from aegisops_mcp.services.cache import analysis


def register(mcp: MCPServer) -> None:
    def _symbol_search_sync(name: str, repo: str = ".") -> dict[str, Any]:
        """Functions, classes and methods named `name` (Python, JavaScript, TypeScript)."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        found: dict[str, list[dict[str, Any]]] = {"python": [], "javascript": []}
        for x in a.index.find(name):
            if x.kind != "module":
                row = {"name": x.qualname, "kind": x.kind, "file": x.file, "line": x.line, "route": x.route}
                found[a.index.modules[x.module].language].append(row)
        return {
            "python": found["python"][: s.max_results],
            "javascript_typescript": found["javascript"][: s.max_results],
        }

    @mcp.tool(annotations=annotations("symbol_search", Permission.READ_ONLY, "Find symbols"))
    async def symbol_search(name: str, repo: str = ".") -> dict[str, Any]:
        """Functions, classes and methods named `name` (Python, JavaScript, TypeScript)."""
        return await asyncio.to_thread(_symbol_search_sync, repo=repo, name=name)

    def _impact_analysis_sync(symbol: str, repo: str = ".") -> dict[str, Any]:
        """What could break if `symbol` changes: callers, endpoints, modules, tests, security, validation steps."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return graphs.impact(a.index, a.graphs, symbol)

    @mcp.tool(annotations=annotations("impact_analysis", Permission.ANALYSIS, "What could break"))
    async def impact_analysis(symbol: str, repo: str = ".") -> dict[str, Any]:
        """What could break if `symbol` changes: callers, endpoints, modules, tests, security, validation steps."""
        return await asyncio.to_thread(_impact_analysis_sync, repo=repo, symbol=symbol)

    def _call_graph_sync(focus: str | None = None, depth: int = 2, repo: str = ".") -> dict[str, Any]:
        """Call graph of Python, JavaScript and TypeScript (nodes and edges), whole or around `focus` (a qualified function name)."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        target = a.index.find(focus)[0].qualname if focus and a.index.find(focus) else focus
        return graphs.graph_json(a.graphs.calls, target, max(1, min(depth, 5)))

    @mcp.tool(annotations=annotations("call_graph", Permission.ANALYSIS, "Call graph"))
    async def call_graph(focus: str | None = None, depth: int = 2, repo: str = ".") -> dict[str, Any]:
        """Call graph of Python, JavaScript and TypeScript (nodes and edges), whole or around `focus` (a qualified function name)."""
        return await asyncio.to_thread(_call_graph_sync, repo=repo, focus=focus, depth=depth)

    def _import_graph_sync(focus: str | None = None, depth: int = 2, repo: str = ".") -> dict[str, Any]:
        """Module import graph, whole or around one module."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return graphs.graph_json(a.graphs.imports, focus, max(1, min(depth, 5)))

    @mcp.tool(annotations=annotations("import_graph", Permission.ANALYSIS, "Import graph"))
    async def import_graph(focus: str | None = None, depth: int = 2, repo: str = ".") -> dict[str, Any]:
        """Module import graph, whole or around one module."""
        return await asyncio.to_thread(_import_graph_sync, repo=repo, focus=focus, depth=depth)

    def _architecture_sync(repo: str = ".") -> dict[str, Any]:
        """Packages, most depended-on modules, import cycles and HTTP endpoints of the repository."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return {**graphs.architecture(a.index, a.graphs), "parse_errors": a.index.parse_errors[:20]}

    @mcp.tool(annotations=annotations("architecture", Permission.ANALYSIS, "Architecture overview"))
    async def architecture(repo: str = ".") -> dict[str, Any]:
        """Packages, most depended-on modules, import cycles and HTTP endpoints of the repository."""
        return await asyncio.to_thread(_architecture_sync, repo=repo)

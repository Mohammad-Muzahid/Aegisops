"""Call graph, import graph, architecture summary and change-impact analysis (NetworkX).

Purpose:
    Answer "what could break if I change X?" from the code itself: direct and indirect callers, the HTTP
    endpoints that reach X, affected modules and tests, security notes and what to run to validate.
Deterministic: graph traversal only. Unresolved calls are counted and reported, never guessed.
"""

import re
from dataclasses import dataclass
from typing import Any

import networkx as nx

from aegisops_mcp.core.errors import ToolError
from aegisops_mcp.services.python_index import CodeIndex, Symbol, resolve_call
from aegisops_mcp.services.test_commands import commands
from aegisops_mcp.services.ts_index import resolve_js

SECURITY_WORDS = re.compile(
    r"auth|login|logout|password|passwd|token|session|permission|role|admin|secret|crypt|hash|sign|verify|jwt|oauth",
    re.I,
)
MAX_CYCLES = 20


@dataclass
class Graphs:
    calls: "nx.DiGraph[str]"
    imports: "nx.DiGraph[str]"
    unresolved: int


def build_graphs(index: CodeIndex) -> Graphs:
    calls: nx.DiGraph[str] = nx.DiGraph()
    unresolved = 0
    for sym in index.symbols.values():
        if sym.kind in ("function", "method") or sym.calls:  # a JS module's own code calls functions too
            calls.add_node(sym.qualname)
            for raw in sym.calls:
                target = _resolve(index, sym, raw)
                if target and target != sym.qualname and index.symbols[target].kind in ("function", "method", "class"):
                    calls.add_edge(sym.qualname, target)
                elif not target and not raw.startswith("?"):
                    unresolved += 1
    imports: nx.DiGraph[str] = nx.DiGraph()
    known = set(index.modules)
    for mod in index.modules.values():
        imports.add_node(mod.name)
        # `from folder import module` names the module itself; `from module import name` names something inside it
        named = (
            {v if v in known else v.rsplit(".", 1)[0] for v in mod.imports.values()}
            if mod.language == "python"
            else set()
        )
        for target in mod.imported_modules | named:
            dest = target if target in known else next((k for k in known if target.startswith(k + ".")), None)
            if dest and dest != mod.name:
                imports.add_edge(mod.name, dest)
    return Graphs(calls, imports, unresolved)


def _resolve(index: CodeIndex, caller: Symbol, raw: str) -> str | None:
    js = index.modules[caller.module].language == "javascript"
    return resolve_js(index, caller, raw) if js else resolve_call(index, caller, raw)


def _sym(index: CodeIndex, qual: str) -> dict[str, Any]:
    s = index.symbols[qual]
    return {"name": qual, "file": s.file, "line": s.line, **({"route": s.route} if s.route else {})}


def impact(index: CodeIndex, graphs: Graphs, symbol: str) -> dict[str, Any]:
    matches = [s for s in index.find(symbol) if s.kind in ("function", "method", "class")]
    if not matches:
        raise ToolError(f"No function, method or class named {symbol} was found")
    if len(matches) > 1:
        return {"ambiguous": True, "candidates": [_sym(index, s.qualname) for s in matches]}
    target = matches[0].qualname
    g = graphs.calls
    direct = set(g.predecessors(target)) if target in g else set()
    every = nx.ancestors(g, target) if target in g else set()
    indirect = every - direct
    reach = every | {target}
    endpoints = sorted(q for q in reach if index.symbols[q].route)
    tests = {q for q in every if index.symbols[q].is_test}
    owner = index.symbols[target].module
    importing_tests = {
        m.name for m in index.modules.values() if m.is_test and owner in nx.descendants(graphs.imports, m.name)
    } if owner in graphs.imports else set()  # fmt: skip
    modules = sorted({index.symbols[q].module for q in reach if not index.symbols[q].is_test})
    security: list[str] = []
    if SECURITY_WORDS.search(target):
        security.append(f"{target} handles security-sensitive logic (name matches authentication/secret words)")
    if endpoints:
        security.append(f"Reachable from {len(endpoints)} HTTP endpoint(s): changes are exposed to callers")
    sensitive_callers = sorted(q for q in every if SECURITY_WORDS.search(q) and not index.symbols[q].is_test)
    if sensitive_callers:
        security.append(f"Security-related callers: {', '.join(sensitive_callers[:5])}")
    with_tests = {s.file for s in index.symbols.values() if s.is_test and s.kind == "function"}  # not helpers
    test_files = sorted(
        f
        for f in {index.symbols[q].file for q in tests} | {index.modules[m].file for m in importing_tests}
        if f in with_tests or f.rsplit("/", 1)[-1].startswith("test_") or f.endswith("_test.py")
    )
    validation = [f"Run: {c}" for c in commands(index.root, test_files)] if test_files else [
        "No test calls or imports this code: add a unit test before changing it"
    ]  # fmt: skip
    if endpoints:
        validation.append(f"Exercise endpoints: {', '.join(index.symbols[q].route or q for q in endpoints[:8])}")
    if security:
        validation.append("Ask for a security review and run the security scan on the changed files")
    return {
        "symbol": _sym(index, target),
        "direct_callers": [_sym(index, q) for q in sorted(direct)],
        "indirect_callers": [_sym(index, q) for q in sorted(indirect)],
        "affected_endpoints": [_sym(index, q) for q in endpoints],
        "affected_modules": modules,
        "affected_tests": test_files,
        "security_implications": security,
        "recommended_validation": validation,
        "risk": _risk(len(every), len(endpoints), bool(security), bool(test_files)),
        "limits": f"{graphs.unresolved} call sites in the repository could not be resolved statically "
        "(dynamic calls, external libraries); callers through those are not listed.",
    }


def _risk(callers: int, endpoints: int, security: bool, tested: bool) -> str:
    score = min(callers, 10) + 3 * min(endpoints, 5) + (5 if security else 0) + (0 if tested else 4)
    return "high" if score >= 12 else "medium" if score >= 5 else "low"


def architecture(index: CodeIndex, graphs: Graphs) -> dict[str, Any]:
    g = graphs.imports
    prod = [m for m in g.nodes if not index.modules[m].is_test]
    sub = g.subgraph(prod)
    cycles = []
    for cycle in nx.simple_cycles(sub):
        cycles.append(cycle)
        if len(cycles) >= MAX_CYCLES:
            break
    fan_in = sorted(((m, sub.in_degree(m)) for m in sub.nodes), key=lambda x: -x[1])[:10]
    fan_out = sorted(((m, sub.out_degree(m)) for m in sub.nodes), key=lambda x: -x[1])[:10]
    packages: dict[str, int] = {}
    for m in prod:
        top = ".".join(m.split(".")[:2])
        packages[top] = packages.get(top, 0) + 1
    return {
        "modules": len(prod),
        "test_modules": len(g.nodes) - len(prod),
        "packages": dict(sorted(packages.items())),
        "most_depended_on": [{"module": m, "imported_by": n} for m, n in fan_in if n],
        "most_dependencies": [{"module": m, "imports": n} for m, n in fan_out if n],
        "import_cycles": cycles,
        "endpoints": [_sym(index, q) for q, s in index.symbols.items() if s.route],
    }


def graph_json(g: "nx.DiGraph[str]", focus: str | None = None, depth: int = 2, limit: int = 300) -> dict[str, Any]:
    """Nodes and edges for drawing (the dashboard uses React Flow). With `focus`, only its neighbourhood."""
    if focus:
        if focus not in g:
            raise ToolError(f"{focus} is not in the graph")
        keep = {focus}
        frontier = {focus}
        for _ in range(depth):
            frontier = {n for f in frontier for n in (*g.predecessors(f), *g.successors(f))} - keep
            keep |= frontier
        g = g.subgraph(keep)
    nodes = list(g.nodes)[:limit]
    allowed = set(nodes)
    edges = [{"from": a, "to": b} for a, b in g.edges if a in allowed and b in allowed]
    return {"nodes": nodes, "edges": edges, "truncated": g.number_of_nodes() > limit}


def package_map(index: CodeIndex, graphs: Graphs, groups: int = 18) -> dict[str, Any]:
    """Folders of production code and how often they import each other, small enough to draw.

    Starts at the top folders and opens the largest one until there are about `groups` of them, so a project that keeps
    everything under one folder is still shown in parts.
    """
    folders = {m.name: tuple(m.name.split(".")[:-1]) or (m.name,) for m in index.modules.values() if not m.is_test}
    group = {name: parts[:1] for name, parts in folders.items()}
    closed: set[tuple[str, ...]] = set()
    while len(set(group.values())) < groups:
        sizes: dict[tuple[str, ...], int] = {}
        for key in group.values():
            sizes[key] = sizes.get(key, 0) + 1
        biggest = max((k for k in sizes if k not in closed), key=lambda k: (sizes[k], k), default=None)
        if biggest is None:
            break
        members = [name for name, key in group.items() if key == biggest]
        if all(folders[name] == biggest for name in members):
            closed.add(biggest)
        for name in members:
            group[name] = folders[name][: len(biggest) + 1]
    names = {name: ".".join(key) for name, key in group.items()}
    modules: dict[str, int] = {}
    for label in names.values():
        modules[label] = modules.get(label, 0) + 1
    links: dict[tuple[str, str], int] = {}
    for a, b in graphs.imports.edges:
        if a in names and b in names and names[a] != names[b]:
            pair = (names[a], names[b])
            links[pair] = links.get(pair, 0) + 1
    shown = sorted(modules, key=lambda k: (-modules[k], k))[: 2 * groups]
    return {
        "packages": [{"name": k, "modules": modules[k]} for k in shown],
        "links": [{"from": a, "to": b, "imports": n} for (a, b), n in links.items() if a in shown and b in shown],
        "hidden": len(modules) - len(shown),
    }

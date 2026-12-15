"""Caches the code index and graphs per repository; rebuilt when any source file changes (newest mtime)."""

from dataclasses import dataclass
from pathlib import Path

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.sandbox import walk
from aegisops_mcp.services.graphs import Graphs, build_graphs
from aegisops_mcp.services.python_index import CodeIndex, build_index
from aegisops_mcp.services.ts_index import SUFFIXES, add_js


@dataclass
class Analysis:
    index: CodeIndex
    graphs: Graphs


_CACHE: dict[Path, tuple[float, int, Analysis]] = {}


def analysis(repo: Path, settings: McpSettings) -> Analysis:
    files = walk(repo, settings.max_files, (".py", *SUFFIXES))
    stamp = max((f.stat().st_mtime for f in files), default=0.0)
    cached = _CACHE.get(repo)
    if cached and cached[0] == stamp and cached[1] == len(files):
        return cached[2]
    index = build_index(repo, settings.max_files, settings.max_file_bytes)
    add_js(index, settings.max_files, settings.max_file_bytes)
    result = Analysis(index, build_graphs(index))
    _CACHE[repo] = (stamp, len(files), result)
    return result

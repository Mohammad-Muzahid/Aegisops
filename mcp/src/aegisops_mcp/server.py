"""AegisOps MCP server entry point.

Purpose:
    Start the MCP server (stdio by default, so Claude Code can launch it) and register every tool module.
Must not contain:
    Tool logic (tools/, services/, adapters/) or agent reasoning (that lives in the backend).
Run:
    `make mcp`, or let Claude Code start it from .mcp.json. Allowed folders: AEGISOPS_MCP_ROOTS (JSON list).
"""

from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.permissions import REGISTRY, Permission, annotations
from aegisops_mcp.tools import register_all

mcp = MCPServer(
    "aegisops",
    version="0.3.0",
    instructions="Read-only engineering intelligence: repository, code graphs, impact analysis, Git, GitHub, "
    "security scanning and tests. Repository arguments must lie inside the configured roots.",
)


@mcp.tool(annotations=annotations("server_info", Permission.READ_ONLY, "Server information"))
def server_info() -> dict[str, Any]:
    """Name, version and the permission class of every tool."""
    return {"name": "aegisops-mcp", "version": "0.3.0", "tools": dict(sorted(REGISTRY.items()))}


register_all(mcp)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

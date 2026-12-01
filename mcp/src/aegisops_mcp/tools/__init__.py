"""MCP tool definitions, one module per capability area.

Each tool: validates its arguments, resolves paths through the sandbox, calls a service, returns JSON.
Each tool declares its permission class (core/permissions.py) when it is registered.
How to add a tool: write the logic in services/ (or a client in adapters/), then add a function in the
matching module here decorated with `@mcp.tool(annotations=annotations(name, Permission.X, title))`,
and a test in mcp/tests/. See docs/mcp.md.
"""

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.tools import code, environment, git, github, repository, security, testing


def register_all(mcp: MCPServer) -> None:
    for module in (repository, code, git, github, security, testing, environment):
        module.register(mcp)

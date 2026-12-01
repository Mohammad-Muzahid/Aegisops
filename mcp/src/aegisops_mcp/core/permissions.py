"""Tool permission classes and the registry of every tool's class.

READ_ONLY reads data; ANALYSIS computes on data it read (may run a scanner); MODIFICATION changes something;
DESTRUCTIVE deletes or cannot be undone. The backend's tool gateway uses this registry to decide whether a
call needs human approval. This server ships READ_ONLY and ANALYSIS tools only.
"""

from enum import StrEnum

from mcp.types import ToolAnnotations


class Permission(StrEnum):
    READ_ONLY = "read_only"
    ANALYSIS = "analysis"
    MODIFICATION = "modification"
    DESTRUCTIVE = "destructive"


REGISTRY: dict[str, Permission] = {}


def annotations(name: str, permission: Permission, title: str) -> ToolAnnotations:
    """Record the tool's class and return the matching MCP hints for clients such as Claude Code."""
    REGISTRY[name] = permission
    return ToolAnnotations(
        title=title,
        read_only_hint=permission in (Permission.READ_ONLY, Permission.ANALYSIS),
        destructive_hint=permission is Permission.DESTRUCTIVE,
        idempotent_hint=permission is not Permission.MODIFICATION,
        open_world_hint=False,
    )

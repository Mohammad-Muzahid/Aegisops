"""Read-only tool access for the dashboard: lists MCP tools and calls READ_ONLY / ANALYSIS tools.

Changing tools (MODIFICATION, DESTRUCTIVE) are refused here: they run only through an approved
investigation. Every call is audited.
"""

import json
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.services.audit import AuditService
from aegisops.services.cache import Cache

router = APIRouter(prefix="/tools", tags=["tools"])
READ = {"read_only", "analysis"}


def _runtime(request: Request) -> Any:
    svc = getattr(request.app.state, "investigations", None)
    if svc is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Tools are not available (runtime not started)")
    return svc._rt


@router.get("")
async def list_tools(request: Request, _: Annotated[Actor, Depends(deps.require(Role.VIEWER))]) -> list[dict[str, Any]]:
    rt = _runtime(request)
    tools = await rt.mcp_server.list_tools()
    return [
        {"name": t.name, "description": (t.description or "").split("\n")[0], "permission": rt.permissions.get(t.name)}
        for t in tools
    ]


@router.post("/{name}")
async def call_tool(
    name: str,
    request: Request,
    who: Annotated[Actor, Depends(deps.require(Role.VIEWER))],
    audit: Annotated[AuditService, Depends(deps.audit)],
    args: dict[str, Any] | None = None,
) -> Any:
    rt = _runtime(request)
    permission = rt.permissions.get(name)
    if permission is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown tool {name}")
    if permission not in READ:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"{name} changes a system; it runs only through an approved investigation"
        )
    cache = Cache(getattr(request.app.state, "redis", None))
    key = f"tool:{name}:{json.dumps(args or {}, sort_keys=True)}"
    return await cache.get_or_set(key, 5, lambda: _call(rt, name, args or {}, who, audit))


async def _call(rt: Any, name: str, args: dict[str, Any], who: Actor, audit: AuditService) -> Any:
    """Runs the tool (results are shared for 5 seconds, so many open dashboards cost one call)."""
    await audit.record(who, "tool.call", name, {"via": "dashboard", "args": args})
    try:
        result = await rt.mcp_server.call_tool(name, args)
    except Exception as exc:
        cause = exc.__cause__ or exc
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"{type(cause).__name__}: {cause}") from None
    if getattr(result, "is_error", False):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, result.content[0].text if result.content else "tool error")
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured.get("result", structured)
    return cast(Any, json.loads(result.content[0].text) if result.content else None)

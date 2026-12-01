"""Audit service: records every important action, append-only. Called by the other services, never by agents
directly (agents act through the tool gateway, which audits tool calls)."""

from typing import Any

from aegisops.domain.models import Actor, AuditEntry
from aegisops.services.store import Store

_SECRET_KEYS = ("password", "secret", "token", "api_key", "apikey", "authorization")


def _redact(details: dict[str, Any]) -> dict[str, Any]:
    """Never store a secret value in the audit log, even if a caller passes one."""
    out: dict[str, Any] = {}
    for key, value in details.items():
        if any(s in key.lower() for s in _SECRET_KEYS):
            out[key] = "[redacted]"
        elif isinstance(value, dict):
            out[key] = _redact(value)
        else:
            out[key] = value
    return out


class AuditService:
    def __init__(self, store: Store) -> None:
        self._store = store

    async def record(
        self, actor: Actor, action: str, target: str | None = None, details: dict[str, Any] | None = None
    ) -> AuditEntry:
        entry = AuditEntry(
            id=0, actor=actor.id, actor_kind=actor.kind, action=action, target=target,
            details=_redact(details or {}),
        )  # fmt: skip
        return await self._store.append_audit(entry)

    async def find(self, limit: int = 50, offset: int = 0) -> tuple[list[AuditEntry], int]:
        return await self._store.list_audit(limit, offset)

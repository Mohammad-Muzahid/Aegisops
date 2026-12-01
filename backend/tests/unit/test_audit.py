from aegisops.domain.models import Actor
from aegisops.services.audit import AuditService
from aegisops.services.store import MemoryStore


async def test_secrets_are_never_written_to_the_audit_log():
    audit = AuditService(MemoryStore())
    entry = await audit.record(
        Actor(id="a"), "config.change", None, {"api_key": "sk-123", "nested": {"Password": "x"}, "port": 1}
    )
    assert entry.details == {"api_key": "[redacted]", "nested": {"Password": "[redacted]"}, "port": 1}

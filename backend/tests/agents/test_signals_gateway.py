import pytest
from mcp.server.mcpserver import MCPServer

from aegisops.agents import signals
from aegisops.tools.gateway import McpGateway, ToolDenied


def test_metric_thresholds():
    m = {"up": 1, "cpu": 0.9, "memory": 0.5, "error_rate": 0.2, "p95_ms": 1500, "db_pool_in_use": 19, "db_pool_max": 20}
    assert set(signals.from_metrics(m)) == {"cpu_saturation", "error_rate_high", "latency_high", "db_pool_exhausted"}
    assert signals.from_metrics({"up": 1, "cpu": 0.2, "error_rate": 0.01}) == []


def test_log_patterns_count_only_warnings_and_errors():
    lines = [
        {"level": "error", "msg": "FATAL: remaining connection slots are reserved"},
        {"level": "info", "msg": "too many connections"},
        {"level": "warning", "msg": "Error 111 connecting to redis:6379. Connection refused."},
        {"level": "error", "msg": "OSError: [Errno 28] No space left on device"},
    ]
    assert signals.from_logs(lines) == {"db_pool_exhausted": 1, "redis_down": 1, "disk_full": 1}


def test_traces_bottleneck_and_security():
    sigs, share = signals.from_traces(
        [{"spans": [{"service": "api", "duration_ms": 100}, {"service": "redis", "duration_ms": 900}]}]
    )
    assert sigs == ["bottleneck:redis"] and share["redis"] == 0.9
    assert signals.from_security({"auth_failures_by_ip": {"1.2.3.4": 50}}) == ["brute_force_suspected"]
    assert signals.from_security({"requests_by_ip": {"a": 900, "b": 60, "c": 40}}) == ["suspicious_traffic"]


@pytest.fixture
def server():
    s = MCPServer("t")

    @s.tool()
    def read_thing() -> dict:
        return {"value": 1}

    @s.tool()
    def restart_service(service: str) -> dict:
        return {"restarted": service}

    return s


async def test_gateway_enforces_allow_list_budget_and_approval(server):
    audit = []

    async def on_call(rec):
        audit.append(rec)

    async def approved(approval_id, tool, args):
        return approval_id == "APR-ok"

    gw = McpGateway(
        server,
        {"read_thing": "read_only", "restart_service": "modification"},
        {"it_ops": {"read_thing"}, "execute": {"restart_service"}},
        max_calls=2,
        on_call=on_call,
        approved=approved,
    )
    assert (await gw.call("it_ops", "read_thing", {}))["value"] == 1
    with pytest.raises(ToolDenied, match="not allowed"):
        await gw.call("it_ops", "restart_service", {"service": "x"})
    with pytest.raises(ToolDenied, match="approved approval"):
        await gw.call("execute", "restart_service", {"service": "x"})
    with pytest.raises(ToolDenied, match="approved approval"):
        await gw.call("execute", "restart_service", {"service": "x"}, approval_id="APR-bad")
    assert (await gw.call("execute", "restart_service", {"service": "x"}, approval_id="APR-ok"))["restarted"] == "x"
    with pytest.raises(ToolDenied, match="budget"):
        await gw.call("it_ops", "read_thing", {})
    assert [r["ok"] for r in audit] == [True, False, False, False, True, False]

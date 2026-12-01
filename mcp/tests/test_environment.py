import json

import httpx
import pytest

from aegisops_mcp.adapters.controller import Controller
from aegisops_mcp.adapters.observability import Loki, Prometheus, Tempo
from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError
from aegisops_mcp.services.environment import Environment, minutes


def prom_handler(request: httpx.Request) -> httpx.Response:
    q = request.url.params["query"]
    value = {
        "sum(rate(http_requests_total": "10",
        'status=~"5.."': "3",
        "histogram_quantile": "4.2",
        "process_resident_memory_bytes{": str(256 * 2**20),
        "deriv(": "1000",
        "sim_db_pool_in_use": "10",
        "sim_db_pool_max": "10",
        "up{": "1",
    }
    v = next((val for key, val in value.items() if key in q), None)
    result = [] if v is None else [{"metric": {"service": "payment-service"}, "value": [0, v]}]
    if 'status=~"5.."' in q:
        result = [{"metric": {}, "value": [0, "3"]}]
    return httpx.Response(200, json={"data": {"result": result}})


def env(prom=prom_handler, loki=None, ctl=None) -> Environment:
    e = Environment.__new__(Environment)
    e.s = McpSettings(_env_file=None)  # type: ignore[call-arg]
    e.prom = Prometheus("http://p", httpx.Client(base_url="http://p", transport=httpx.MockTransport(prom)))
    e.loki = Loki(
        "http://l",
        httpx.Client(
            base_url="http://l",
            transport=httpx.MockTransport(loki or (lambda r: httpx.Response(200, json={"data": {"result": []}}))),
        ),
    )
    e.tempo = Tempo(
        "http://t",
        httpx.Client(
            base_url="http://t", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"traces": []}))
        ),
    )
    e.ctl = Controller(
        "http://127.0.0.1:8210",
        httpx.Client(
            base_url="http://127.0.0.1:8210",
            transport=httpx.MockTransport(ctl or (lambda r: httpx.Response(200, json=[]))),
        ),
    )
    return e


def test_service_metrics_computes_rates_and_ratios():
    m = env().service_metrics("payment-service", "5m")
    assert m["rps"] == 10 and m["error_rate"] == 0.3
    assert m["p95_ms"] == 4200
    assert m["memory"] == 0.5 and m["memory_mb"] == 256
    assert (m["db_pool_in_use"], m["db_pool_max"]) == (10, 10)


def test_logs_query_filters_level_and_reads_lines():
    seen = {}

    def loki(request: httpx.Request) -> httpx.Response:
        seen["q"] = request.url.params["query"]
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": [
                        {
                            "stream": {"service_name": "payment-service", "detected_level": "error"},
                            "values": [["2", "pool exhausted"], ["1", "timed out"]],
                        }
                    ]
                }
            },
        )

    out = env(loki=loki).logs("payment-service", "error", "15m", 10, contains="pool")
    assert seen["q"] == '{service_name="payment-service"} | detected_level=~"error|critical|fatal" |= "pool"'
    assert [ln["msg"] for ln in out["lines"]] == ["pool exhausted", "timed out"]
    assert out["counts"] == {"error": 2}


@pytest.mark.parametrize("bad", ['x" or 1=1', "Payment Service", "../etc"])
def test_inputs_cannot_inject_queries(bad):
    with pytest.raises(ToolError):
        env().logs(bad)
    with pytest.raises(ToolError):
        env().logs("payment-service", contains='a"} |~ ".*')


def test_window_validation():
    assert minutes("15m") == 15 and minutes("2h") == 120
    for bad in ("0m", "25h", "15", "1d", "5s"):
        with pytest.raises(ToolError):
            minutes(bad)


def test_controller_must_be_local():
    with pytest.raises(ToolError):
        Controller("https://prod.example.com")


def test_remediation_calls_the_controller():
    calls = []

    def ctl(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(200, json={"ok": True})

    e = env(ctl=ctl)
    e.ctl.post("/restart/payment-service")
    e.ctl.post("/scale/payment-service", {"replicas": 3})
    assert calls == [("POST", "/restart/payment-service", {}), ("POST", "/scale/payment-service", {"replicas": 3})]

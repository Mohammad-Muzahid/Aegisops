"""Prometheus metrics of AegisOps itself (scraped at /metrics; dashboard "AegisOps platform" in Grafana).

What is measured: API latency, agent step latency and failures, tool calls and latency, LLM calls, tokens and
cost, investigation queue depth, database pool, evaluation scores.
"""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP = Histogram("aegisops_http_request_seconds", "API request latency", ["method", "route", "status"],
                 buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))  # fmt: skip
AGENT = Histogram("aegisops_agent_seconds", "Agent step latency", ["agent", "outcome"],
                  buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300))  # fmt: skip
TOOL_CALLS = Counter("aegisops_tool_calls_total", "Tool calls through the gateway", ["tool", "outcome"])
TOOL_SECONDS = Histogram(
    "aegisops_tool_seconds", "Tool call latency", ["tool"], buckets=(0.01, 0.05, 0.1, 0.5, 1, 2, 5, 15)
)
LLM_CALLS = Counter("aegisops_llm_calls_total", "Model calls", ["model", "task", "outcome"])
LLM_TOKENS = Counter("aegisops_llm_tokens_total", "Model tokens", ["model", "direction"])
LLM_COST = Counter("aegisops_llm_cost_usd_total", "Model cost in US dollars (priced models only)", ["model"])
LLM_SECONDS = Histogram(
    "aegisops_llm_seconds", "Model call latency", ["model"], buckets=(0.5, 1, 2, 5, 10, 20, 40, 80, 160)
)
INVESTIGATIONS = Counter("aegisops_investigations_total", "Investigations finished", ["outcome"])
QUEUE_DEPTH = Gauge("aegisops_queue_depth", "Investigation jobs waiting or running")
DB_POOL = Gauge("aegisops_db_pool_connections", "Database pool connections", ["state"])
EVAL_SCORE = Gauge("aegisops_eval_score", "Latest evaluation score", ["metric"])


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST

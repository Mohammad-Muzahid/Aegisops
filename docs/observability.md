# Observability

## Two kinds of observability

| What | Where it goes | Look at it in |
|---|---|---|
| The simulated company (metrics, logs, traces) | Prometheus, Loki, Tempo through the OpenTelemetry Collector | Grafana → AegisOps → "Simulated company" |
| AegisOps itself (API, agents, tools, model calls, queue, evaluations) | `/metrics` scraped by Prometheus; API traces to Tempo | Grafana → AegisOps → "AegisOps platform" |
| Agent runs: every model call, tool call, token count, cost, evaluation score | Langfuse | http://127.0.0.1:3103 |

```text
services ──OTLP──► otel-collector ──► Tempo (traces)
         │                        └─► Loki (logs, native OTLP)
         └─/metrics◄── Prometheus ◄── AegisOps /metrics
                          │
                       Grafana (Prometheus + Loki + Tempo, trace → logs links)

LangGraph agents ──► Langfuse: one trace per investigation, a span per agent and tool call, a generation
                    per model call (tokens, cost), evaluation scores
```

## Ports (127.0.0.1 only)

| Service | URL |
|---|---|
| Grafana | http://127.0.0.1:3101 (anonymous viewer; admin password in .env) |
| Prometheus | http://127.0.0.1:9091 |
| Loki | http://127.0.0.1:3102 |
| Tempo | http://127.0.0.1:3201 |
| OTLP (gRPC / HTTP) | 127.0.0.1:4319 / 4320 |
| Langfuse | http://127.0.0.1:3103 (`make langfuse`; about 2 GB of memory) |

## AegisOps metrics

`aegisops_http_request_seconds`, `aegisops_agent_seconds{agent,outcome}`, `aegisops_tool_calls_total{tool,outcome}`,
`aegisops_tool_seconds`, `aegisops_llm_calls_total`, `aegisops_llm_tokens_total{model,direction}`,
`aegisops_llm_cost_usd_total`, `aegisops_llm_seconds`, `aegisops_investigations_total{outcome}`,
`aegisops_queue_depth`, `aegisops_eval_score{metric}`.

## Alerts (Prometheus rules)

High error rate (> 5 % for 2 min), database pool exhausted (≥ 95 % for 1 min), service down (1 min).

## Add a monitoring integration

1. Client in `mcp/src/aegisops_mcp/adapters/` (read-only).
2. Queries in `mcp/src/aegisops_mcp/services/environment.py` (deterministic, validated inputs).
3. Tool in `mcp/src/aegisops_mcp/tools/environment.py` with a permission class.
4. Allow the tool for the agents that need it in `backend/src/aegisops/tools/gateway.py` (`ALLOW`).
5. Scrape or data-source configuration in `infrastructure/`.

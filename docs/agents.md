# Agents

| Agent | Collects (tools) | Decides | Never |
|---|---|---|---|
| Supervisor | long-term memory (similar past incidents) | classification (keywords), which specialists run, next round | collect live evidence, decide the cause |
| IT Operations | service_health, service_metrics, logs_search, traces_slowest | — (signals by fixed thresholds; model interprets) | read code, change anything |
| Database | db_stats, logs_search | — | write to a database |
| Software Engineering | deployments_recent, git tools, test_impact, run_tests | — | change code, deploy |
| Security | security_events, secret_scan, dependency_vulnerabilities | — | show a secret |
| RCA | runbook search (cited) | ranked root causes with confidence | execute, query systems |
| Remediation | — | plan, rollback, validation, risk | execute |
| Execution | the approved changing tools only | — | run anything not approved; retry a change |
| Validation | service_metrics after a settle time | recovered or not (fixed thresholds) | resolve without evidence |
| Reporting | — | report; model writes only the summary | change the certainty of a statement |

## Evidence, signals and statements

1. **Evidence**: every tool result becomes an `Evidence` record with an id, its source, and whether it is live
   (system) or retrieved knowledge (runbook, past incident).
2. **Signals**: fixed detectors (`agents/signals.py`) turn evidence into signals such as `db_pool_exhausted`.
3. **Statements**: each finding is labelled fact, observation, inference, hypothesis or recommendation. The
   model must cite evidence ids; invented ids are removed and an unsupported fact becomes a hypothesis.

## Root cause

`agents/catalog.py` lists each cause with the signals that support it and its remediation. The RCA agent
scores causes from live signals only, retrieves runbook sections, then asks the reasoning model to review.
Confidence = 0.6 × signal support + 0.4 × model confidence when they agree; a cause without signal support is
capped at 0.4. Below the confidence threshold (0.7) nothing is executed.

## Add an agent

1. `backend/src/aegisops/agents/<name>/agent.py` implementing `Agent.run(state, ctx) -> AgentResult`.
2. Register it in `orchestration/runtime.py` and add its node and edges in `orchestration/graph.py`.
3. Give it tools in `tools/gateway.py` (`ALLOW`), least privilege.
4. Tests in `backend/tests/agents/` and an evaluation scenario in `evaluations/scenarios/`.

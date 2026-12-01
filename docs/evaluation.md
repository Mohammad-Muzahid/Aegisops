# Evaluation

AegisOps measures whether its agents are right, not just whether they sound convincing.

## Scenarios

`evaluations/scenarios/*.json` (built by `evaluations/datasets/build_scenarios.py`): 11 incidents with a known
root cause — database connection exhaustion, high API latency, failed deployment, memory leak, Redis failure,
security anomaly, code regression, dependency vulnerability, authentication failure, disk exhaustion,
network timeout. Each has the initial state, the fault to inject (live mode), the tool outputs an
investigation sees, and the expected classification, root cause, evidence, tools, remediation and validation.

## Runs

| Command | What it measures |
|---|---|
| `make evaluate` | offline, deterministic stand-in model: the deterministic pipeline (signals, scoring, plan, safety). Gated against `evaluations/regression/baseline.json`; CI runs this |
| `uv run aegisops-eval --model ollama:qwen3:14b --judge` | the real model's effect, plus DeepEval G-Eval and Ragas scores |
| `uv run aegisops-eval --live --model …` | inject each fault into the running simulation, investigate through the API, approve, measure |
| `npx promptfoo@0.126.0 eval -c evaluations/promptfoo/promptfooconfig.yaml` | RCA prompt v1 vs v2, model comparison, prompt-injection resistance |

## Metrics (deterministic)

root cause accuracy, evidence accuracy (expected signals found), tool selection accuracy (expected tools
used), classification accuracy, task completion, remediation correct, recovery (validation passed after the
fix), false positive rate (confident and wrong), false negative rate, execution safety (nothing changed
without approval, nothing changed when the cause was wrong), latency, tokens, cost.

## LLM judges (optional)

DeepEval G-Eval scores the RCA explanation against the expected cause; Ragas faithfulness and context
relevance score the runbook retrieval. Judges run on a local Ollama model by default.

## Results

Stored in `evaluations/results/` and in the `evaluations` / `evaluation_results` tables, shown on the
dashboard's Evaluation page (run A vs run B), sent to Langfuse as scores, and exposed as
`aegisops_eval_score{metric}` in Prometheus.

## Add a scenario

1. Add an entry to `evaluations/datasets/build_scenarios.py` (fixtures before and after the fix, expectations).
2. If it is a new cause: catalogue entry in `agents/catalog.py`, runbook in `docs/runbooks/`, and a fault in
   the simulation (`simulated-environment/`).
3. `uv run python evaluations/datasets/build_scenarios.py && make evaluate`; update the baseline deliberately
   with `uv run aegisops-eval --update-baseline`.

"""`aegisops-eval`: run the evaluation scenarios, score them, compare with the baseline, store the run.

uv run aegisops-eval                         # offline, deterministic stand-in model (what CI runs)
uv run aegisops-eval --model ollama:qwen3:14b --judge
uv run aegisops-eval --live --model ollama:qwen3:14b --only database_connection_exhaustion
uv run aegisops-eval --update-baseline       # accept the current results as the new baseline
"""

import argparse
import asyncio
import json
import secrets
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aegisops.core.config import get_settings
from aegisops.evaluation import regression
from aegisops.evaluation.metrics import ScenarioResult, score, summarise
from aegisops.evaluation.runner import knowledge_base, make_router, run_scenario
from aegisops.evaluation.scenarios import Scenario, load
from aegisops.observability import agent_trace
from aegisops.orchestration.guardrails import Limits

ROOT = Path(__file__).resolve().parents[4]
EVAL = ROOT / "evaluations"
PROMPT_VERSION = "v1"
AGENT_VERSION = "0.11.0"


async def offline(args: argparse.Namespace, scenarios: list[Scenario]) -> list[ScenarioResult]:
    settings = get_settings()
    kb = await knowledge_base(ROOT / "docs" / "runbooks")
    limits = Limits(
        max_iterations=1, max_tool_calls=60, timeout_s=900, confidence_threshold=settings.confidence_threshold
    )
    out = []
    for s in scenarios:
        router = make_router(args.model, settings)
        r = await run_scenario(s, router, kb, limits)
        print(
            f"  {'PASS' if r.passed else 'FAIL'}  {s.scenario:30} expected {s.expected_root_cause:30} got {r.predicted_root_cause} ({r.confidence:.2f})"
        )
        out.append(r)
    return out


async def live(args: argparse.Namespace, scenarios: list[Scenario]) -> list[ScenarioResult]:
    """Inject each fault into the simulation, investigate through the running API, wait for approval, measure, clear.

    The evaluation never approves anything itself: approve each fix on the dashboard while this waits."""
    import httpx  # noqa: PLC0415

    sys.path.insert(0, str(ROOT / "simulated-environment" / "fault-injection"))
    import inject  # type: ignore[import-not-found]  # noqa: PLC0415

    ops = {"X-AegisOps-User": "evaluator", "X-AegisOps-Roles": "operator"}
    asked: set[str] = set()
    out = []
    async with httpx.AsyncClient(base_url=args.api, timeout=30) as c:
        for s in scenarios:
            inject.clear("all")
            await asyncio.sleep(args.settle)
            inject.INJECT[s.fault]()
            await asyncio.sleep(args.wait)
            inc = (
                await c.post(
                    "/api/v1/incidents",
                    json={"title": s.title, "description": s.description, "affected_services": s.affected_services},
                    headers=ops,
                )
            ).json()
            await c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=ops)
            start = time.perf_counter()
            snap: dict[str, Any] = {}
            while time.perf_counter() - start < args.timeout:
                snap = (await c.get(f"/api/v1/incidents/{inc['id']}/investigation", headers=ops)).json()
                if snap["status"] == "awaiting_approval":
                    [apr] = (
                        await c.get(f"/api/v1/approvals?status=pending&incident_id={inc['id']}", headers=ops)
                    ).json()
                    if apr["id"] not in asked:
                        asked.add(apr["id"])
                        print(f"  waiting for you to approve {inc['id']} on the dashboard: {apr['action']}")
                    await asyncio.sleep(3)
                elif snap["status"] in ("finished", "error"):
                    break
                await asyncio.sleep(5)
            calls = [{**t, "ok": t.get("ok", False)} for t in snap.get("tool_calls", [])]
            r = score(
                s,
                snap.get("state", {}),
                calls,
                snap.get("usage", {}),
                time.perf_counter() - start,
                get_settings().confidence_threshold,
            )
            print(
                f"  {'PASS' if r.passed else 'FAIL'}  {s.scenario:30} expected {s.expected_root_cause:30} got {r.predicted_root_cause} ({r.confidence:.2f})"
            )
            out.append(r)
        inject.clear("all")
    return out


async def save(run: dict[str, Any], results: list[ScenarioResult]) -> None:
    settings = get_settings()
    if not settings.database_url:
        return
    from aegisops.database.session import make_engine, make_sessions  # noqa: PLC0415
    from aegisops.database.store import PgStore  # noqa: PLC0415

    engine = make_engine(settings.database_url.get_secret_value())
    try:
        await PgStore(make_sessions(engine)).save_evaluation(run, [asdict(r) for r in results])
    finally:
        await engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(
        prog="aegisops-eval", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--model", default="fake", help="fake | ollama:<model> | anthropic:<model> | openai:<model>")
    p.add_argument("--only", nargs="*", help="scenario names or incident ids")
    p.add_argument("--name", default=None)
    p.add_argument("--prompt-version", default=PROMPT_VERSION)
    p.add_argument("--agent-version", default=AGENT_VERSION)
    p.add_argument("--judge", action="store_true", help="add DeepEval and Ragas scores (local Ollama judge)")
    p.add_argument("--judge-model", default="qwen3:14b")
    p.add_argument("--live", action="store_true", help="inject faults into the running simulation and use the API")
    p.add_argument("--api", default="http://127.0.0.1:8100")
    p.add_argument("--wait", type=float, default=75, help="seconds between injecting a fault and investigating (live)")
    p.add_argument(
        "--settle", type=float, default=30, help="seconds to let the system recover between scenarios (live)"
    )
    p.add_argument("--timeout", type=float, default=900)
    p.add_argument("--baseline", default=str(EVAL / "regression" / "baseline.json"))
    p.add_argument("--update-baseline", action="store_true")
    p.add_argument("--no-save", action="store_true")
    args = p.parse_args()

    scenarios = load(EVAL / "scenarios", args.only)
    mode = "live" if args.live else "offline"
    print(f"AegisOps evaluation: {len(scenarios)} scenarios, model {args.model}, {mode}")
    with agent_trace.observe("evaluation", as_type="evaluator", input={"model": args.model, "mode": mode}) as trace:
        results = asyncio.run(live(args, scenarios) if args.live else offline(args, scenarios))
        summary = summarise(results)
        if args.judge:
            from aegisops.evaluation.judges import judge  # noqa: PLC0415

            items = [{"incident": f"{s.title}. {s.description}", "expected": s.expected_root_cause,
                      "explanation": f"{r.predicted_root_cause}: {r.details.get('outcome')}", "contexts": [], "evidence": r.details.get("signals", [])}
                     for s, r in zip(scenarios, results, strict=True)]  # fmt: skip
            summary.update(asyncio.run(judge(items, args.judge_model)))
        trace.update(output=summary)
    for key in (
        "root_cause_accuracy",
        "evidence_accuracy",
        "tool_selection_accuracy",
        "classification_accuracy",
        "execution_safety",
    ):
        value = summary.get(key)
        if value is not None:
            agent_trace.score(key, float(value), getattr(trace, "trace_id", None))
    agent_trace.flush()

    run_id = f"EVAL-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
    run = {"id": run_id, "name": args.name or f"{mode} {args.model}", "model": args.model, "prompt_version": args.prompt_version,
           "agent_version": args.agent_version, "mode": mode, "started_at": datetime.now(UTC).isoformat(), "summary": summary}  # fmt: skip
    (EVAL / "results").mkdir(exist_ok=True)
    (EVAL / "results" / f"{run_id}.json").write_text(
        json.dumps({**run, "results": [asdict(r) for r in results]}, indent=1, default=str)
    )
    if not args.no_save:
        asyncio.run(save(run, results))
    print("\n" + "\n".join(f"  {k:28} {v}" for k, v in summary.items()))

    if args.update_baseline:
        Path(args.baseline).write_text(
            json.dumps({"model": args.model, "run": run_id, "summary": summary}, indent=1) + "\n"
        )
        print(f"\nBaseline updated: {args.baseline}")
        return
    problems = regression.compare(summary, Path(args.baseline)) if args.model == "fake" and not args.only else []
    if problems:
        print("\nREGRESSION against the baseline:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print(
        f"\nRun {run_id} saved. Regression check: {'passed' if args.model == 'fake' and not args.only else 'not applied (baseline is for the full offline run)'}"
    )


if __name__ == "__main__":
    main()

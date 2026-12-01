"""Deterministic signal detectors: turn tool output into normalised signals with fixed thresholds.

Signals are the shared vocabulary between specialists and the RCA agent ("db_pool_exhausted",
"recent_deployment"…). Thresholds live here, in code, so they are testable and explainable; no LLM decides
whether 95% pool usage is "exhausted".
"""

import re
from typing import Any

T = {
    "cpu": 0.85,
    "memory": 0.90,
    "memory_trend_per_min": 0.01,
    "error_rate": 0.05,
    "p95_ms": 1000,
    "disk": 0.90,
    "db_pool": 0.95,
    "auth_failures_per_ip": 20,
    "auth_failure_rate": 0.2,
    "requests_per_ip_share": 0.5,
}

LOG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "db_pool_exhausted",
        re.compile(r"pool (is )?exhausted|too many connections|remaining connection slots|QueuePool limit", re.I),
    ),
    ("db_slow_query", re.compile(r"slow query|statement timeout|canceling statement", re.I)),
    ("timeouts", re.compile(r"timed? ?out|deadline exceeded", re.I)),
    ("out_of_memory", re.compile(r"out ?of ?memory|MemoryError|OOMKilled|cannot allocate", re.I)),
    (
        "redis_down",
        re.compile(r"redis.*(refused|unavailable|down|connection error)|Error \d+ connecting to .*:6379", re.I),
    ),
    ("disk_full", re.compile(r"no space left|disk (is )?full|ENOSPC", re.I)),
    (
        "auth_failures_logged",
        re.compile(
            r"invalid (token|signature)|signature verification failed|authentication failed|401 unauthori[sz]ed", re.I
        ),
    ),
    ("config_error", re.compile(r"config(uration)? error|missing (setting|env)|KeyError|invalid configuration", re.I)),
    ("dependency_timeout", re.compile(r"(upstream|dependency|downstream) .*(timeout|unavailable)|503 from", re.I)),
    (
        "code_exception",
        re.compile(r"\b(ValueError|TypeError|AttributeError|ZeroDivisionError|IndexError)\b|Traceback", re.I),
    ),
]


def from_metrics(m: dict[str, Any]) -> list[str]:
    s: list[str] = []
    if m.get("up") == 0:
        s.append("service_down")
    if (m.get("cpu") or 0) >= T["cpu"]:
        s.append("cpu_saturation")
    if (m.get("memory") or 0) >= T["memory"]:
        s.append("memory_high")
    if (m.get("memory_trend") or 0) >= T["memory_trend_per_min"]:
        s.append("memory_growing")
    if (m.get("error_rate") or 0) >= T["error_rate"]:
        s.append("error_rate_high")
    if (m.get("p95_ms") or 0) >= T["p95_ms"]:
        s.append("latency_high")
    if (m.get("disk_used") or 0) >= T["disk"]:
        s.append("disk_full")
    if m.get("redis_up") == 0:
        s.append("redis_down")
    used, cap = m.get("db_pool_in_use"), m.get("db_pool_max")
    if used is not None and cap and used / cap >= T["db_pool"]:
        s.append("db_pool_exhausted")
    return s


def from_logs(lines: list[dict[str, Any]]) -> dict[str, int]:
    """Signal → number of log lines showing it (only warning and error lines count)."""
    counts: dict[str, int] = {}
    for line in lines:
        if str(line.get("level", "")).lower() not in ("error", "warning", "warn", "critical", "fatal"):
            continue
        for signal, rx in LOG_PATTERNS:
            if rx.search(str(line.get("msg", ""))):
                counts[signal] = counts.get(signal, 0) + 1
    return counts


def from_db(d: dict[str, Any]) -> list[str]:
    s: list[str] = []
    used, cap = d.get("connections") or 0, d.get("max_connections") or 0
    if cap and used / cap >= T["db_pool"]:
        s.append("db_pool_exhausted")
    if (d.get("waiting") or 0) > 0:
        s.append("db_connections_waiting")
    if d.get("slow_queries"):
        s.append("db_slow_query")
    if (d.get("locks_waiting") or 0) > 0:
        s.append("db_lock_contention")
    if (d.get("idle_in_transaction") or 0) >= 3:
        s.append("db_transactions_held_open")
    for pool in (d.get("app_pools") or {}).values():
        if pool.get("max") and (pool.get("in_use") or 0) / pool["max"] >= T["db_pool"]:
            s.append("db_pool_exhausted")
        if (pool.get("waiting") or 0) > 0:
            s.append("db_connections_waiting")
    return list(dict.fromkeys(s))


def from_traces(traces: list[dict[str, Any]]) -> tuple[list[str], dict[str, float]]:
    """Signals and the share of slow-trace time spent in each service (bottleneck)."""
    share: dict[str, float] = {}
    total = 0.0
    errors = 0
    for t in traces:
        for span in t.get("spans", []):
            own = float(span.get("self_ms", span.get("duration_ms", 0)))  # self time when known
            share[span["service"]] = share.get(span["service"], 0) + own
            total += own
            errors += 1 if span.get("error") else 0
    share = {k: round(v / total, 3) for k, v in share.items()} if total else {}
    s = []
    if share:
        top, frac = max(share.items(), key=lambda x: x[1])
        if frac >= 0.5:
            s.append(f"bottleneck:{top}")
    if errors:
        s.append("trace_errors")
    return s, share


def from_security(e: dict[str, Any]) -> list[str]:
    s: list[str] = []
    fails = e.get("auth_failures_by_ip") or {}
    total_fail = sum(fails.values())
    top_ip_fails = max(fails.values(), default=0)
    if top_ip_fails >= T["auth_failures_per_ip"] and top_ip_fails / max(total_fail, 1) >= 0.5:
        s.append("brute_force_suspected")  # one address causes most failures
    edge = sum((e.get("requests_by_ip") or {}).values())
    if edge >= 50 and total_fail / edge >= T["auth_failure_rate"] and len(fails) >= 5:
        s.append("auth_failure_rate_high")  # many clients failing: a key or configuration problem, not an attacker
    by_ip = e.get("requests_by_ip") or {}
    total = sum(by_ip.values())
    # one client sending most traffic, among several clients (a single internal caller is normal)
    if total >= 100 and len(by_ip) >= 3 and max(by_ip.values()) / total >= T["requests_per_ip_share"]:
        s.append("suspicious_traffic")
    return s

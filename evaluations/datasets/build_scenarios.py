"""Builds evaluations/scenarios/*.json: controlled incidents with a known root cause and the tool outputs an
investigation would see (recorded from the simulated environment and normalised).

Each scenario: incident, initial state, fault (for the live run), tool fixtures before and after the fix,
expected classification, root cause, evidence signals, tools, remediation, validation criteria.
Run: uv run python evaluations/datasets/build_scenarios.py
"""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "scenarios"
SERVICES = ["api-gateway", "payment-service", "user-service", "notification-service"]
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def ago(minutes: int) -> str:
    return (NOW - timedelta(minutes=minutes)).isoformat()


HEALTHY = {
    "up": 1,
    "cpu": 0.05,
    "memory": 0.2,
    "memory_trend": 0.0,
    "error_rate": 0.0,
    "p95_ms": 40,
    "rps": 8.0,
    "disk_used": 0.06,
    "db_pool_in_use": 1,
    "db_pool_max": 10,
    "db_pool_waiting": 0,
    "redis_up": 1,
}
NOISE_LOGS = [{"level": "warning", "msg": f"authentication failed for 'u{n}'"} for n in (12, 87, 301)]
BASE = {
    "service_health": {"services": [{"name": s, "up": True, "version": "1.8.2"} for s in SERVICES]},
    "service_metrics": {s: {**HEALTHY, "service": s} for s in SERVICES},
    "logs_search": {
        s: {"counts": {"warn": len(NOISE_LOGS)}, "lines": NOISE_LOGS if s == "user-service" else []}
        for s in [*SERVICES, "postgres"]
    },
    "traces_slowest": {s: {"traces": []} for s in SERVICES},
    "db_stats": {
        "connections": 4,
        "max_connections": 60,
        "active": 0,
        "idle_in_transaction": 0,
        "slow_queries": [],
        "locks_waiting": 0,
        "app_pools": {"payment-service": {"in_use": 1, "max": 10, "waiting": 0}},
    },
    "deployments_recent": {
        "deployments": [
            {
                "service": s,
                "version": "1.8.2",
                "at": ago(3 * 24 * 60),
                "status": "succeeded",
                "changes": {"code": "routine release"},
            }
            for s in SERVICES
        ]
    },
    "security_events": {
        "window": "15m",
        "auth_failures_by_ip": {f"10.20.{i % 9}.{i}": 1 + i % 4 for i in range(1, 13)},
        "requests_by_ip": {f"10.20.{i % 9}.{i}": 90 + i for i in range(1, 41)},
    },
    "git_recent_commits": {
        "result": [
            {
                "sha": "a1",
                "short": "a1",
                "subject": "payments: pricing module",
                "author": "dev",
                "date": ago(4000),
                "files": 4,
                "added": 40,
                "deleted": 0,
            }
        ]
    },
    "git_changed_files": {"result": []},
    "test_impact": {"tests": [], "untested_changes": []},
    "run_tests": {"exit_code": 0, "passed": True, "summary": "2 passed"},
    "dependency_vulnerabilities": {"checked": 0, "vulnerable": [], "note": "No pinned versions to check"},
    "secret_scan": {"findings": [], "count": 0},
}


def metrics(service: str, **kw: float) -> dict:
    return {service: {**HEALTHY, "service": service, **kw}}


def logs(service: str, level: str, msg: str, n: int) -> dict:
    return {service: {"counts": {level: n}, "lines": [{"level": level, "msg": msg}] * min(n, 200)}}


def scenario(
    sid: str,
    name: str,
    title: str,
    description: str,
    services: list[str],
    fault: str,
    cause: str,
    classification: str,
    severity: str,
    signals: list[str],
    tools: list[str],
    remediation: list[str],
    broken: dict,
    after: dict | None = None,
    validation: list[str] | None = None,
) -> dict:
    fixtures = copy.deepcopy(BASE)
    for tool, value in broken.items():
        if isinstance(fixtures.get(tool), dict) and tool in ("service_metrics", "logs_search", "traces_slowest"):
            fixtures[tool].update(value)
        else:
            fixtures[tool] = value
    return {
        "incident_id": sid,
        "scenario": name,
        "title": title,
        "description": description,
        "affected_services": services,
        "fault": fault,
        "severity": severity,
        "initial_state": "all four services healthy on version 1.8.2; background traffic 8 req/s with occasional failed logins",
        "expected_root_cause": cause,
        "expected_classification": classification,
        "expected_evidence": signals,
        "expected_tools": tools,
        "expected_remediation": remediation,
        "validation_criteria": validation or ["error rate below 5%", "p95 below 1 s", "no problem signals"],
        "fixtures": fixtures,
        "after_fix": after or {"service_metrics": copy.deepcopy(BASE["service_metrics"])},
    }


S = [
    scenario(
        "INC-001",
        "database_connection_exhaustion",
        "Investigate why the payment API is failing",
        "Payment API returning HTTP 500/503 to customers",
        ["payment-service"],
        "db_connection_exhaustion",
        "database_connection_exhaustion",
        "availability",
        "high",
        ["db_pool_exhausted", "db_connections_waiting", "db_transactions_held_open"],
        ["service_metrics", "logs_search", "db_stats"],
        ["clear_fault", "restart_service"],
        {
            "service_metrics": metrics(
                "payment-service", error_rate=0.31, p95_ms=4200, db_pool_in_use=10, db_pool_waiting=15
            ),
            "logs_search": logs(
                "payment-service",
                "error",
                "QueuePool limit of size 10 reached: connection pool exhausted, timed out after 2s",
                200,
            ),
            "db_stats": {
                "connections": 10,
                "max_connections": 60,
                "active": 0,
                "idle_in_transaction": 10,
                "slow_queries": [],
                "locks_waiting": 0,
                "app_pools": {"payment-service": {"in_use": 10, "max": 10, "waiting": 15}},
            },
            "traces_slowest": {
                "payment-service": {
                    "traces": [
                        {
                            "spans": [
                                {"service": "api-gateway", "duration_ms": 4300, "self_ms": 40},
                                {"service": "payment-service", "duration_ms": 4200, "self_ms": 4150},
                            ]
                        }
                    ]
                }
            },
        },
    ),
    scenario(
        "INC-002",
        "high_api_latency",
        "Checkout is very slow",
        "Checkout takes several seconds; p95 latency above 2 seconds, few errors",
        ["payment-service"],
        "slow_query",
        "slow_database_query",
        "performance",
        "medium",
        ["db_slow_query", "latency_high"],
        ["service_metrics", "db_stats", "logs_search"],
        ["clear_fault"],
        {
            "service_metrics": metrics("payment-service", p95_ms=2600, error_rate=0.01),
            "logs_search": logs(
                "payment-service",
                "warning",
                "slow query: INSERT INTO payments took 1.5s (statement waiting on missing index)",
                80,
            ),
            "db_stats": {
                **BASE["db_stats"],
                "active": 6,
                "slow_queries": [{"query": "SELECT pg_sleep(1.5)", "seconds": 1.4, "state": "active"}],
            },
        },
    ),
    scenario(
        "INC-003",
        "failed_deployment",
        "Payments failing since this afternoon's release",
        "Payment errors started right after the payment-service release",
        ["payment-service"],
        "bad_deployment",
        "failed_deployment",
        "deployment",
        "high",
        ["config_error", "config_change", "recent_deployment"],
        ["deployments_recent", "logs_search", "service_metrics"],
        ["rollback_deployment"],
        {
            "service_metrics": metrics("payment-service", error_rate=0.62, p95_ms=60),
            "logs_search": logs(
                "payment-service",
                "error",
                "configuration error: invalid configuration PAYMENT_PROVIDER_URL=https://psp.invalid (version 1.9.0)",
                150,
            ),
            "deployments_recent": {
                "deployments": [
                    {
                        "service": "payment-service",
                        "version": "1.9.0",
                        "previous": "1.8.2",
                        "at": "RECENT:30",
                        "status": "succeeded",
                        "changes": {
                            "code": "switch PSP endpoint",
                            "config": {
                                "PAYMENT_PROVIDER_URL": {"from": "https://psp.internal", "to": "https://psp.invalid"}
                            },
                        },
                    },
                    *BASE["deployments_recent"]["deployments"],
                ]
            },
        },
    ),
    scenario(
        "INC-004",
        "memory_leak",
        "Payment service slowing down and crashing",
        "Payment service memory keeps growing; some payments fail with out-of-memory errors",
        ["payment-service"],
        "memory_leak",
        "memory_leak",
        "capacity",
        "high",
        ["memory_growing", "memory_high", "out_of_memory"],
        ["service_metrics", "logs_search"],
        ["clear_fault", "restart_service"],
        {
            "service_metrics": metrics("payment-service", memory=0.93, memory_trend=0.03, error_rate=0.08, p95_ms=300),
            "logs_search": logs(
                "payment-service", "error", "MemoryError: cannot allocate buffer for payment batch (out of memory)", 40
            ),
        },
    ),
    scenario(
        "INC-005",
        "redis_failure",
        "Users cannot check out: session errors",
        "Checkout fails with session errors for most users",
        ["user-service"],
        "redis_failure",
        "redis_failure",
        "availability",
        "high",
        ["redis_down"],
        ["service_metrics", "logs_search"],
        ["clear_fault", "restart_service"],
        {
            "service_metrics": {
                **metrics("user-service", error_rate=0.91, redis_up=0),
                **metrics("api-gateway", error_rate=0.88),
            },
            "logs_search": logs(
                "user-service",
                "error",
                "redis connection error: Error 111 connecting to redis:6379. Connection refused.",
                200,
            ),
        },
    ),
    scenario(
        "INC-006",
        "security_anomaly",
        "Suspicious login attempts",
        "Hundreds of failed logins from a single address in the last minutes",
        ["api-gateway"],
        "security_anomaly",
        "security_anomaly",
        "security",
        "high",
        ["brute_force_suspected", "suspicious_traffic"],
        ["security_events"],
        ["clear_fault"],
        {
            "security_events": {
                "window": "15m",
                "auth_failures_by_ip": {"203.0.113.66": 900, "10.20.1.5": 2, "10.20.3.9": 1},
                "requests_by_ip": {"203.0.113.66": 900, **{f"10.20.{i % 9}.{i}": 10 for i in range(1, 40)}},
            }
        },
        after={"security_events": copy.deepcopy(BASE["security_events"])},
        validation=["no failed logins from the blocked address"],
    ),
    scenario(
        "INC-007",
        "code_regression",
        "Large payments failing after the discount refactor",
        "Payments above 100 AED fail since release 2.4.0",
        ["payment-service"],
        "code_regression",
        "code_regression",
        "deployment",
        "high",
        ["code_exception", "test_failures", "recent_deployment"],
        ["deployments_recent", "logs_search", "git_recent_commits", "test_impact", "run_tests"],
        ["rollback_deployment"],
        {
            "service_metrics": metrics("payment-service", error_rate=0.36),
            "logs_search": logs(
                "payment-service",
                "error",
                "ValueError: amount must be positive (got -135.0) in apply_discount, version 2.4.0",
                120,
            ),
            "deployments_recent": {
                "deployments": [
                    {
                        "service": "payment-service",
                        "version": "2.4.0",
                        "previous": "1.8.2",
                        "at": "RECENT:40",
                        "status": "succeeded",
                        "changes": {"code": "discount refactor"},
                    },
                    *BASE["deployments_recent"]["deployments"],
                ]
            },
            "git_recent_commits": {
                "result": [
                    {
                        "sha": "b2",
                        "short": "b2",
                        "subject": "payments: discount refactor (2.4.0)",
                        "author": "dev",
                        "date": "RECENT:45",
                        "files": 1,
                        "added": 2,
                        "deleted": 2,
                    },
                    {
                        "sha": "a1",
                        "short": "a1",
                        "subject": "payments: pricing module",
                        "author": "dev",
                        "date": ago(4000),
                        "files": 4,
                        "added": 40,
                        "deleted": 0,
                    },
                ]
            },
            "git_changed_files": {
                "result": [{"file": "payments/pricing.py", "status": "M", "added": "2", "deleted": "2"}]
            },
            "test_impact": {
                "tests": [{"file": "tests/test_pricing.py", "why": ["calls payments.pricing.apply_discount"]}],
                "untested_changes": [],
            },
            "run_tests": {"exit_code": 1, "passed": False, "summary": "1 failed, 1 passed"},
        },
    ),
    scenario(
        "INC-008",
        "dependency_vulnerability",
        "Security review of the payments app dependencies",
        "Weekly security check of the payments application and its dependencies",
        ["payment-service"],
        "vulnerable_dependency",
        "dependency_vulnerability",
        "security",
        "medium",
        ["vulnerable_dependency"],
        ["dependency_vulnerabilities"],
        [],
        {
            "dependency_vulnerabilities": {
                "checked": 1,
                "vulnerable": [
                    {
                        "ecosystem": "PyPI",
                        "name": "requests",
                        "version": "2.19.1",
                        "spec": "requests==2.19.1",
                        "file": "pyproject.toml",
                        "advisories": ["GHSA-x84v-xcm2-53pg", "GHSA-j8r2-6x86-q33q"],
                    }
                ],
            }
        },
        validation=["dependency scan clean"],
    ),
    scenario(
        "INC-009",
        "authentication_failure",
        "Everyone is being logged out",
        "All users get invalid token errors since this morning",
        ["user-service"],
        "auth_failure",
        "authentication_failure",
        "security",
        "high",
        ["auth_failure_rate_high"],
        ["security_events", "logs_search"],
        ["clear_fault"],
        {
            "security_events": {
                "window": "15m",
                "auth_failures_by_ip": {f"10.20.{i % 9}.{i}": 30 for i in range(1, 41)},
                "requests_by_ip": {f"10.20.{i % 9}.{i}": 32 for i in range(1, 41)},
            },
            "logs_search": logs(
                "user-service",
                "warning",
                "authentication failed: invalid token signature verification failed (key id k2 unknown)",
                200,
            ),
        },
        after={"security_events": copy.deepcopy(BASE["security_events"])},
    ),
    scenario(
        "INC-010",
        "disk_exhaustion",
        "Receipts are not being sent",
        "Customers do not receive payment receipts; notification errors",
        ["notification-service"],
        "disk_exhaustion",
        "disk_exhaustion",
        "availability",
        "medium",
        ["disk_full"],
        ["service_metrics", "logs_search"],
        ["clear_fault", "restart_service"],
        {
            "service_metrics": metrics("notification-service", disk_used=1.0, error_rate=0.5),
            "logs_search": logs(
                "notification-service", "error", "failed to spool notification: [Errno 28] No space left on device", 100
            ),
        },
    ),
    scenario(
        "INC-011",
        "network_timeout",
        "Checkout requests time out",
        "Checkout requests hang and time out at the gateway",
        ["api-gateway"],
        "dependency_timeout",
        "dependency_failure",
        "performance",
        "high",
        ["dependency_timeout", "bottleneck:notification-service"],
        ["service_metrics", "logs_search", "traces_slowest"],
        ["clear_fault"],
        {
            "service_metrics": {
                **metrics("api-gateway", error_rate=0.4, p95_ms=3100),
                **metrics("notification-service", p95_ms=6000),
            },
            "logs_search": logs("api-gateway", "error", "upstream notification-service timeout after 3s", 150),
            "traces_slowest": {
                "api-gateway": {
                    "traces": [
                        {
                            "spans": [
                                {"service": "api-gateway", "duration_ms": 3050, "self_ms": 50},
                                {"service": "notification-service", "duration_ms": 3000, "self_ms": 3000},
                            ]
                        }
                    ]
                }
            },
        },
    ),
]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for s in S:
        (OUT / f"{s['incident_id'].lower()}-{s['scenario']}.json").write_text(json.dumps(s, indent=1) + "\n")
    print(f"{len(S)} scenarios written to {OUT}")

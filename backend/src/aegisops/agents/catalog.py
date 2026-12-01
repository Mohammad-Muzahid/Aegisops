"""Root-cause catalogue: which signals support each cause, and the remediation each cause calls for.

Deterministic and reviewable. The RCA agent scores every cause against the signals the specialists found;
the model then reviews the top candidates against the evidence. Adding a cause = one entry here, a runbook
in docs/runbooks/, and an evaluation scenario.
"""

from dataclasses import dataclass, field

from aegisops.domain.enums import ToolPermission


@dataclass(frozen=True)
class Step:
    action: str  # MCP tool
    target: str  # default service (replaced by the service the evidence points at, when known)
    description: str
    permission: ToolPermission = ToolPermission.MODIFICATION
    fault: str | None = None  # for clear_fault: which cause it removes in the simulation


@dataclass(frozen=True)
class Cause:
    name: str
    title: str
    signals: dict[str, float]  # signal → weight
    required: tuple[str, ...] = ()  # at least one of these must be present
    remediation: tuple[Step, ...] = field(default_factory=tuple)
    rollback: str = "Restart restores the previous state; no data is changed."
    validation: tuple[str, ...] = ()


CAUSES: list[Cause] = [
    Cause(
        "database_connection_exhaustion",
        "Database connection pool exhausted",
        {
            "db_pool_exhausted": 3,
            "db_connections_waiting": 1.5,
            "db_transactions_held_open": 2,
            "timeouts": 0.5,
            "error_rate_high": 0.5,
            "bottleneck:postgres": 0.5,
        },
        required=("db_pool_exhausted",),
        remediation=(
            Step(
                "clear_fault",
                "payment-service",
                "Fix: commit transactions before slow work (removes held connections)",
                fault="db_connection_exhaustion",
            ),
            Step("restart_service", "payment-service", "Restart to release connections still held"),
        ),
        validation=("error rate below 5%", "pool usage below 95%"),
    ),
    Cause(
        "slow_database_query",
        "Slow database query",
        {"db_slow_query": 3, "latency_high": 1, "bottleneck:postgres": 1},
        required=("db_slow_query",),
        remediation=(Step("clear_fault", "payment-service", "Fix: add the missing index", fault="slow_query"),),
        validation=("p95 latency below 1 s",),
    ),
    Cause(
        "memory_leak",
        "Memory leak",
        {"memory_growing": 2.5, "memory_high": 1.5, "out_of_memory": 2},
        required=("memory_growing", "out_of_memory", "memory_high"),
        remediation=(
            Step("clear_fault", "payment-service", "Fix: stop retaining request buffers", fault="memory_leak"),
            Step("restart_service", "payment-service", "Restart to return memory to baseline"),
        ),
        validation=("memory below 90%", "error rate below 5%"),
    ),
    Cause(
        "redis_failure",
        "Redis (session store) unreachable",
        {"redis_down": 3, "error_rate_high": 0.5},
        required=("redis_down",),
        remediation=(
            Step("clear_fault", "user-service", "Restore the session store address", fault="redis_failure"),
            Step("restart_service", "user-service", "Restart to reconnect to Redis"),
        ),
        validation=("Redis reachable", "error rate below 5%"),
    ),
    Cause(
        "failed_deployment",
        "Bad configuration in the latest deployment",
        {"config_error": 3, "config_change": 2, "recent_deployment": 1, "error_rate_high": 0.5},
        required=("config_error", "config_change"),
        remediation=(
            Step("rollback_deployment", "payment-service", "Roll back to the previous version and configuration"),
        ),
        rollback="Re-deploy the rolled-back version if needed.",
        validation=("error rate below 5%",),
    ),
    Cause(
        "code_regression",
        "Code regression in the latest release",
        {"code_exception": 2.5, "test_failures": 2.5, "recent_deployment": 1.5, "error_rate_high": 0.5},
        required=("code_exception", "test_failures"),
        remediation=(Step("rollback_deployment", "payment-service", "Roll back the release with the regression"),),
        rollback="Re-deploy the release after the fix.",
        validation=("error rate below 5%",),
    ),
    Cause(
        "authentication_failure",
        "Authentication failing for valid users",
        {"auth_failure_rate_high": 3, "auth_failures_logged": 0.5, "error_rate_high": 0.5},
        required=("auth_failure_rate_high",),
        remediation=(Step("clear_fault", "user-service", "Roll out the current signing key", fault="auth_failure"),),
        validation=("401 rate back to baseline",),
    ),
    Cause(
        "dependency_failure",
        "Downstream dependency timing out",
        {"dependency_timeout": 2.5, "timeouts": 1.5, "bottleneck:notification-service": 1.5, "latency_high": 0.5},
        required=("dependency_timeout", "bottleneck:notification-service"),
        remediation=(
            Step("clear_fault", "notification-service", "Restore the slow dependency", fault="dependency_timeout"),
        ),
        validation=("no upstream timeouts",),
    ),
    Cause(
        "disk_exhaustion",
        "Disk volume full",
        {"disk_full": 3, "error_rate_high": 0.3},
        required=("disk_full",),
        remediation=(
            Step(
                "clear_fault",
                "notification-service",
                "Fix: clean up spooled files after sending",
                fault="disk_exhaustion",
            ),
            Step("restart_service", "notification-service", "Restart to clear the spool volume"),
        ),
        validation=("volume usage below 90%",),
    ),
    Cause(
        "security_anomaly",
        "Brute-force / suspicious traffic",
        {"brute_force_suspected": 3, "suspicious_traffic": 1.5},
        required=("brute_force_suspected", "suspicious_traffic"),
        remediation=(
            Step("clear_fault", "api-gateway", "Block the attacking address at the edge", fault="security_anomaly"),
        ),
        rollback="Remove the block.",
        validation=("no failed logins from the blocked address",),
    ),
    Cause(
        "dependency_vulnerability",
        "Vulnerable dependency pinned",
        {"vulnerable_dependency": 3},
        required=("vulnerable_dependency",),
        remediation=(),
        validation=("dependency scan clean",),
    ),
]
BY_NAME = {c.name: c for c in CAUSES}


STRONG = 6.0  # total signal weight that counts as complete evidence


def score(signals: set[str]) -> list[tuple[Cause, float, list[str]]]:
    """Each cause's support in [0, 1] with the signals that support it. Causes without a required signal score 0.

    support = 0.5 x coverage (share of the cause's signal weight seen) + 0.5 x strength (weight seen / STRONG).
    Coverage alone would let a cause with two small signals beat one with five strong ones.
    """
    out = []
    for cause in CAUSES:
        if cause.required and not signals & set(cause.required):
            continue
        hit = [s for s in cause.signals if s in signals]
        weight = sum(cause.signals[s] for s in hit)
        coverage = weight / sum(cause.signals.values())
        strength = min(1.0, weight / STRONG)
        out.append((cause, round(0.5 * coverage + 0.5 * strength, 3), hit))
    return sorted(out, key=lambda x: -x[1])

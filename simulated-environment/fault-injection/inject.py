"""Controlled fault injection for the simulated company (local Docker network only).

    python simulated-environment/fault-injection/inject.py list
    python simulated-environment/fault-injection/inject.py inject db_connection_exhaustion
    python simulated-environment/fault-injection/inject.py clear all

Every function talks only to the simulation's deployment controller (127.0.0.1:8210). Nothing here can reach
a real system. Code scenarios (regression, vulnerable dependency) also build a small demo Git repository in
data/sim-repo that the Software Engineering and Security agents analyse.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CONTROLLER = os.environ.get("SIM_CONTROLLER_URL", "http://127.0.0.1:8210")
REPO = Path(os.environ.get("SIM_REPO", Path(__file__).resolve().parents[2] / "data" / "sim-repo"))

if urlparse(CONTROLLER).hostname not in ("127.0.0.1", "localhost", "controller"):
    raise SystemExit("Fault injection only talks to the local simulation controller")


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = Request(f"{CONTROLLER}{path}", data=data, method=method, headers={"content-type": "application/json"})  # noqa: S310
    with urlopen(req, timeout=10) as r:  # noqa: S310  (fixed local URL, checked above)
        return json.loads(r.read() or b"null")


def inject_db_failure(hold_s: float = 8) -> Any:
    """Payment requests keep their transaction open: the connection pool runs out."""
    return _call("POST", "/faults/db_connection_exhaustion", {"params": {"hold_s": hold_s}})


def inject_latency() -> Any:
    """Payment inserts wait 1.5 s (missing index / slow query)."""
    return _call("POST", "/faults/slow_query", {})


def inject_memory_pressure() -> Any:
    """Payment service retains 1 MB per request (capped at 400 MB)."""
    return _call("POST", "/faults/memory_leak", {})


def inject_redis_failure() -> Any:
    """User service can no longer reach its session store."""
    return _call("POST", "/faults/redis_failure", {})


def inject_auth_failure() -> Any:
    """User service rejects every token (signing key rotated without rollout)."""
    return _call("POST", "/faults/auth_failure", {})


def inject_dependency_timeout() -> Any:
    """Notification service answers after 6 s; the gateway times out at 3 s."""
    return _call("POST", "/faults/dependency_timeout", {})


def inject_disk_exhaustion() -> Any:
    """Notification service spools 2 MB per request into a 64 MB volume until it is full."""
    return _call("POST", "/faults/disk_exhaustion", {})


def inject_security_anomaly() -> Any:
    """One address (203.0.113.66) sends a burst of failed logins."""
    return _call("POST", "/faults/security_anomaly", {})


def inject_bad_deployment() -> Any:
    """Payment service 1.9.0 ships with an invalid payment-provider address."""
    return _call(
        "POST",
        "/deploy",
        {
            "service": "payment-service",
            "version": "1.9.0",
            "config": {"PAYMENT_PROVIDER_URL": "https://psp.invalid"},
            "note": "switch PSP endpoint",
        },
    )


def inject_code_regression() -> Any:
    """Payment service 2.4.0 ships a discount bug (commit in data/sim-repo breaks a test)."""
    build_sim_repo(regression=True)
    return _call("POST", "/deploy", {"service": "payment-service", "version": "2.4.0", "note": "discount refactor"})


def inject_vulnerable_dependency() -> Any:
    """The demo repository pins requests 2.19.1, which has published security advisories."""
    build_sim_repo(vulnerable=True)
    return {"repo": str(REPO), "pinned": "requests==2.19.1"}


def clear(name: str = "all") -> Any:
    if name == "all":
        out = _call("DELETE", "/faults")
        state = {s["name"]: s for s in _call("GET", "/services")}
        if state["payment-service"]["version"] != "1.8.2":
            _call("POST", "/rollback/payment-service")
        return out
    return _call("DELETE", f"/faults/{name}")


def _git(*args: str) -> None:
    subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True)


def build_sim_repo(regression: bool = False, vulnerable: bool = False) -> Path:
    """A small payment library with history; optional bad commit and vulnerable pin."""
    REPO.mkdir(parents=True, exist_ok=True)
    if not (REPO / ".git").exists():
        _git("init", "-q", "-b", "main")
        _git("config", "user.email", "dev@shop.example")
        _git("config", "user.name", "Shop Developer")
        (REPO / "payments").mkdir(exist_ok=True)
        (REPO / "tests").mkdir(exist_ok=True)
        (REPO / "payments" / "__init__.py").write_text("")
        (REPO / "payments" / "pricing.py").write_text(
            "def apply_discount(amount: float, percent: float) -> float:\n"
            "    return round(amount * (1 - percent / 100), 2)\n\n\n"
            "def charge(amount: float, percent: float = 0) -> float:\n"
            "    total = apply_discount(amount, percent)\n"
            "    if total <= 0:\n"
            "        raise ValueError('amount must be positive')\n"
            "    return total\n"
        )
        (REPO / "tests" / "test_pricing.py").write_text(
            "from payments.pricing import apply_discount, charge\n\n\n"
            "def test_discount():\n    assert apply_discount(200, 10) == 180\n\n\n"
            "def test_charge_large_amount():\n    assert charge(150, 10) == 135\n"
        )
        (REPO / "pyproject.toml").write_text(
            '[project]\nname = "shop-payments"\nversion = "1.8.2"\ndependencies = ["httpx>=0.27"]\n'
        )
        _git("add", ".")
        _git("commit", "-q", "-m", "payments: pricing module")
    if (
        regression
        and "discount refactor"
        not in subprocess.run(
            ["git", "-C", str(REPO), "log", "--format=%s"], capture_output=True, text=True, check=True
        ).stdout
    ):
        (REPO / "payments" / "pricing.py").write_text(
            "def apply_discount(amount: float, percent: float) -> float:\n"
            "    # refactor: percent now given as a fraction\n"
            "    return round(amount * (1 - percent), 2)\n\n\n"
            "def charge(amount: float, percent: float = 0) -> float:\n"
            "    total = apply_discount(amount, percent)\n"
            "    if total <= 0:\n"
            "        raise ValueError('amount must be positive')\n"
            "    return total\n"
        )
        _git("commit", "-qam", "payments: discount refactor (2.4.0)")
    if vulnerable:
        (REPO / "pyproject.toml").write_text(
            '[project]\nname = "shop-payments"\nversion = "1.8.2"\ndependencies = ["httpx>=0.27", "requests==2.19.1"]\n'
        )
        _git("commit", "-qam", "deps: add requests for legacy PSP client")
    return REPO


INJECT = {
    "db_connection_exhaustion": inject_db_failure,
    "slow_query": inject_latency,
    "memory_leak": inject_memory_pressure,
    "redis_failure": inject_redis_failure,
    "auth_failure": inject_auth_failure,
    "dependency_timeout": inject_dependency_timeout,
    "disk_exhaustion": inject_disk_exhaustion,
    "security_anomaly": inject_security_anomaly,
    "bad_deployment": inject_bad_deployment,
    "code_regression": inject_code_regression,
    "vulnerable_dependency": inject_vulnerable_dependency,
}


if __name__ == "__main__":
    cmd = sys.argv[1:] or ["list"]
    if cmd[0] == "list":
        print("\n".join(f"{k:28} {v.__doc__}" for k, v in INJECT.items()))
    elif cmd[0] == "inject" and len(cmd) == 2 and cmd[1] in INJECT:
        print(json.dumps(INJECT[cmd[1]](), indent=1))
    elif cmd[0] == "clear":
        print(json.dumps(clear(cmd[1] if len(cmd) > 1 else "all"), indent=1))
    else:
        raise SystemExit(f"usage: inject.py list | inject <{'|'.join(INJECT)}> | clear [name|all]")

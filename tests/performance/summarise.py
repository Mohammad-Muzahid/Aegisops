"""Turns Locust's CSV stats into tests/performance/results/latest.json (read by the dashboard) and samples
AegisOps's own resource use from Prometheus during the run."""

import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
PROM = "http://127.0.0.1:9091/api/v1/query?query="


def prom(q: str) -> float | None:
    try:
        with urlopen(PROM + quote(q), timeout=5) as r:  # noqa: S310  (local Prometheus)
            rows = json.load(r)["data"]["result"]
        return round(float(rows[0]["value"][1]), 2) if rows else None
    except (OSError, ValueError, KeyError, IndexError):
        return None


def api_process() -> dict[str, float | None]:
    """CPU and memory of the API process (ps), since Prometheus's process collector is Linux-only."""
    import subprocess

    try:
        pid = subprocess.run(
            ["lsof", "-ti", "tcp:8100", "-sTCP:LISTEN"], capture_output=True, text=True, check=False
        ).stdout.split()[0]
        cpu, rss = subprocess.run(
            ["ps", "-o", "%cpu=,rss=", "-p", pid], capture_output=True, text=True, check=False
        ).stdout.split()
        return {"api_cpu_percent": float(cpu), "api_memory_mb": round(int(rss) / 1024, 1)}
    except (IndexError, ValueError, OSError):
        return {"api_cpu_percent": None, "api_memory_mb": None}


def investigations() -> dict[str, object]:
    """Outcome of the investigations started during the run (read from the API)."""
    try:
        req = __import__("urllib.request").request.Request(
            "http://127.0.0.1:8100/api/v1/investigations?limit=200",
            headers={"X-AegisOps-User": "loadtest", "X-AegisOps-Roles": "viewer"},
        )
        with urlopen(req, timeout=10) as r:  # noqa: S310  (local API)
            rows = json.load(r)
    except (OSError, ValueError):
        return {}
    by: dict[str, int] = {}
    for x in rows:
        by[x["status"]] = by.get(x["status"], 0) + 1
    return {"by_status": by}


def stats(prefix: str) -> list[dict[str, str]]:
    with open(f"{prefix}_stats.csv", newline="") as fh:
        return list(csv.DictReader(fh))


def main(prefix: str, users: int, duration: int, second: str | None = None) -> None:
    rows = stats(prefix)

    def conv(r: dict[str, str]) -> dict[str, object]:
        n = int(r["Request Count"])
        return {
            "name": r["Name"],
            "requests": n,
            "rps": round(float(r["Requests/s"]), 2),
            "p50_ms": int(float(r["50%"] or 0)),
            "p95_ms": int(float(r["95%"] or 0)),
            "p99_ms": int(float(r["99%"] or 0)),
            "error_rate": round(int(r["Failure Count"]) / n, 4) if n else 0.0,
        }

    endpoints = [conv(r) for r in rows if r["Name"] != "Aggregated"]
    extra = {}
    if second:
        inv_rows = stats(second)
        extra["investigation_profile"] = {
            "endpoints": [conv(r) for r in inv_rows if r["Name"] != "Aggregated"],
            **investigations(),
        }
    total = conv(next(r for r in rows if r["Name"] == "Aggregated"))
    resources = {
        **api_process(),
        "db_connections_checked_out": prom('aegisops_db_pool_connections{state="checked_out"}'),
        "investigations_finished": prom("sum(aegisops_investigations_total)"),
        "queue_depth": prom("aegisops_queue_depth"),
    }
    out = {
        "run_at": datetime.now(UTC).isoformat(),
        "users": users,
        "duration_s": duration,
        "endpoints": endpoints,
        "totals": {k: v for k, v in total.items() if k != "name"},
        "resources": resources,
    }
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "latest.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["totals"]), json.dumps(resources))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else None)

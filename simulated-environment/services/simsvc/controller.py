"""Deployment controller of the simulated company: versions, configuration, deployments, restarts, faults,
and database statistics. Services poll `/state/<service>`; fault injection and AegisOps's remediation tools
call the other endpoints. Local simulation only: it controls nothing outside this Docker network.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

STATE_FILE = Path(os.environ.get("STATE_FILE", "/state/controller.json"))
SERVICES = ["api-gateway", "payment-service", "user-service", "notification-service"]
FAULTS = {  # fault → service it affects by default
    "db_connection_exhaustion": "payment-service",
    "slow_query": "payment-service",
    "memory_leak": "payment-service",
    "redis_failure": "user-service",
    "auth_failure": "user-service",
    "dependency_timeout": "notification-service",
    "disk_exhaustion": "notification-service",
    "security_anomaly": "*",
}
app = FastAPI(title="deployment-controller")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _initial() -> dict[str, Any]:
    old = (datetime.now(UTC) - timedelta(days=3)).isoformat()
    return {
        "services": {
            s: {
                "version": "1.8.2",
                "config": {"PAYMENT_PROVIDER_URL": "https://psp.internal"} if s == "payment-service" else {},
                "replicas": 2,
                "restart_generation": 0,
            }
            for s in SERVICES
        },
        "deployments": [
            {
                "id": i + 1,
                "service": s,
                "version": "1.8.2",
                "previous": "1.8.1",
                "at": old,
                "status": "succeeded",
                "changes": {"code": "routine release"},
            }
            for i, s in enumerate(SERVICES)
        ],
        "faults": {},
        "actions": [],
    }


def load() -> dict[str, Any]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return _initial()


def save(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1))


def _service(state: dict[str, Any], name: str) -> dict[str, Any]:
    if name not in state["services"]:
        raise HTTPException(404, f"unknown service {name}")
    return state["services"][name]


def _act(state: dict[str, Any], action: str, detail: dict[str, Any]) -> None:
    state["actions"].append({"at": _now(), "action": action, **detail})
    state["actions"] = state["actions"][-200:]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/state/{service}")
def service_state(service: str) -> dict[str, Any]:
    state = load()
    s = _service(state, service)
    return {"faults": state["faults"], **s}


@app.get("/services")
def services() -> list[dict[str, Any]]:
    return [{"name": n, **s} for n, s in load()["services"].items()]


class FaultIn(BaseModel):
    service: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


@app.get("/faults")
def faults() -> dict[str, Any]:
    return {"active": load()["faults"], "available": FAULTS}


@app.post("/faults/{name}")
def inject(name: str, body: FaultIn) -> dict[str, Any]:
    if name not in FAULTS:
        raise HTTPException(404, f"unknown fault {name}; available: {sorted(FAULTS)}")
    state = load()
    state["faults"][name] = {"service": body.service or FAULTS[name], "since": _now(), **body.params}
    _act(state, "fault.inject", {"fault": name})
    save(state)
    return state["faults"][name]


@app.delete("/faults/{name}")
def clear(name: str) -> dict[str, Any]:
    state = load()
    removed = state["faults"].pop(name, None)
    _act(state, "fault.clear", {"fault": name})
    save(state)
    return {"cleared": name, "was_active": removed is not None}


@app.delete("/faults")
def clear_all() -> dict[str, Any]:
    state = load()
    n = len(state["faults"])
    state["faults"] = {}
    save(state)
    return {"cleared": n}


class DeployIn(BaseModel):
    service: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    config: dict[str, Any] = Field(default_factory=dict)
    note: str = ""


@app.get("/deployments")
def deployments(limit: int = 20) -> list[dict[str, Any]]:
    return list(reversed(load()["deployments"]))[:limit]


@app.post("/deploy")
def deploy(body: DeployIn) -> dict[str, Any]:
    state = load()
    s = _service(state, body.service)
    changes: dict[str, Any] = {"code": body.note or f"release {body.version}"}
    if body.config:
        changes["config"] = {k: {"from": s["config"].get(k), "to": v} for k, v in body.config.items()}
    record = {
        "id": len(state["deployments"]) + 1,
        "service": body.service,
        "version": body.version,
        "previous": s["version"],
        "previous_config": dict(s["config"]),
        "at": _now(),
        "status": "succeeded",
        "changes": changes,
    }
    s["version"] = body.version
    s["config"] = {**s["config"], **body.config}
    state["deployments"].append(record)
    _act(state, "deploy", {"service": body.service, "version": body.version})
    save(state)
    return record


@app.post("/rollback/{service}")
def rollback(service: str) -> dict[str, Any]:
    state = load()
    s = _service(state, service)
    last = next(
        (
            d
            for d in reversed(state["deployments"])
            if d["service"] == service
            and d["status"] == "succeeded"
            and d["version"] == s["version"]
            and "previous_config" in d
        ),
        None,
    )
    if last is None:
        raise HTTPException(409, f"no deployment of {service} to roll back")
    last["status"] = "rolled_back"
    record = {
        "id": len(state["deployments"]) + 1,
        "service": service,
        "version": last["previous"],
        "previous": s["version"],
        "at": _now(),
        "status": "succeeded",
        "changes": {"code": f"rollback of {s['version']}", "config": "restored"},
    }
    s["version"], s["config"] = last["previous"], last["previous_config"]
    s["restart_generation"] += 1
    state["deployments"].append(record)
    _act(state, "rollback", {"service": service, "to": record["version"]})
    save(state)
    return record


@app.post("/restart/{service}")
def restart(service: str) -> dict[str, Any]:
    state = load()
    s = _service(state, service)
    s["restart_generation"] += 1
    # a restart releases what a fault was holding (connections, memory, files) but not its cause
    _act(state, "restart", {"service": service})
    save(state)
    return {"restarted": service, "generation": s["restart_generation"]}


class ScaleIn(BaseModel):
    replicas: int = Field(ge=1, le=10)


@app.post("/scale/{service}")
def scale(service: str, body: ScaleIn) -> dict[str, Any]:
    state = load()
    s = _service(state, service)
    before, s["replicas"] = s["replicas"], body.replicas
    _act(state, "scale", {"service": service, "from": before, "to": body.replicas})
    save(state)
    return {"service": service, "replicas": body.replicas, "previous": before}


@app.get("/actions")
def actions(limit: int = 50) -> list[dict[str, Any]]:
    return list(reversed(load()["actions"]))[:limit]


@app.get("/db_stats")
async def db_stats() -> dict[str, Any]:
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], timeout=3)
    try:
        max_conn = int(await conn.fetchval("SHOW max_connections"))
        rows = await conn.fetch(
            "SELECT state, wait_event_type, now() - query_start AS age, left(query, 120) AS query "
            "FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
        locks = await conn.fetchval("SELECT count(*) FROM pg_locks WHERE NOT granted")
    finally:
        await conn.close()
    slow = [
        {"query": r["query"], "seconds": round(r["age"].total_seconds(), 2), "state": r["state"]}
        for r in rows
        if r["age"] is not None and r["age"].total_seconds() > 1 and r["state"] == "active"
    ]
    idle_tx = sum(1 for r in rows if r["state"] == "idle in transaction")
    return {
        "connections": len(rows),
        "max_connections": max_conn,
        "active": sum(1 for r in rows if r["state"] == "active"),
        "idle_in_transaction": idle_tx,
        "slow_queries": slow[:10],
        "locks_waiting": int(locks),
    }

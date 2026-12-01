"""Read-only clients for Prometheus, Loki and Tempo (HTTP APIs)."""

import time
from typing import Any

import httpx

from aegisops_mcp.core.errors import ToolError, UnavailableError


class _Http:
    def __init__(self, base: str, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(base_url=base, timeout=15)
        self._base = base

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            r = self._client.get(path, params=params)
        except httpx.HTTPError as exc:
            raise UnavailableError(f"{self._base} not reachable: {exc}") from None
        if r.status_code >= 400:
            raise ToolError(f"{self._base}{path} returned {r.status_code}: {r.text[:200]}")
        return r.json()


class Prometheus(_Http):
    def query(self, promql: str) -> list[dict[str, Any]]:
        data = self.get("/api/v1/query", {"query": promql})
        return list(data.get("data", {}).get("result", []))

    def query_range(self, promql: str, minutes: int, step_s: int) -> list[dict[str, Any]]:
        end = time.time()
        data = self.get(
            "/api/v1/query_range", {"query": promql, "start": end - minutes * 60, "end": end, "step": step_s}
        )
        return list(data.get("data", {}).get("result", []))

    def scalar(self, promql: str) -> float | None:
        rows = self.query(promql)
        if not rows:
            return None
        value = float(rows[0]["value"][1])
        return None if value != value else value  # NaN → None  # noqa: PLR0124

    def by_label(self, promql: str, label: str) -> dict[str, float]:
        return {r["metric"].get(label, ""): float(r["value"][1]) for r in self.query(promql)}


class Loki(_Http):
    def query_range(self, logql: str, minutes: int, limit: int) -> list[dict[str, Any]]:
        end = time.time_ns()
        start = end - minutes * 60 * 1_000_000_000
        data = self.get(
            "/loki/api/v1/query_range",
            {"query": logql, "start": start, "end": end, "limit": limit, "direction": "backward"},
        )
        lines = []
        for stream in data.get("data", {}).get("result", []):
            labels = stream.get("stream", {})
            for ts, line in stream.get("values", []):
                level = (labels.get("detected_level") or "").lower()
                service = labels.get("service_name")
                lines.append(
                    {
                        "ts": int(ts),
                        "service": service,
                        "level": level,
                        "msg": line[:500],
                        "trace_id": labels.get("trace_id"),
                    }
                )
        lines.sort(key=lambda x: -x["ts"])
        return lines[:limit]


class Tempo(_Http):
    def search(self, service: str, minutes: int, limit: int, min_ms: int = 0) -> list[dict[str, Any]]:
        now = int(time.time())
        params: dict[str, Any] = {
            "tags": f"service.name={service}",
            "limit": limit,
            "start": now - minutes * 60,
            "end": now,
        }
        if min_ms:
            params["minDuration"] = f"{min_ms}ms"
        return list(self.get("/api/search", params).get("traces", []))

    def spans(self, trace_id: str) -> list[dict[str, Any]]:
        data = self.get(f"/api/traces/{trace_id}")
        out = []
        for batch in data.get("batches", data.get("resourceSpans", [])):
            attrs = {a["key"]: a["value"].get("stringValue") for a in batch.get("resource", {}).get("attributes", [])}
            service = attrs.get("service.name", "unknown")
            for scope in batch.get("scopeSpans", batch.get("instrumentationLibrarySpans", [])):
                for s in scope.get("spans", []):
                    dur = (int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"])) / 1e6
                    code = s.get("status", {}).get("code")
                    out.append({"name": s["name"], "service": service, "duration_ms": round(dur, 1),
                                "error": code in (2, "STATUS_CODE_ERROR"), "id": s.get("spanId"),
                                "parent": s.get("parentSpanId") or None})  # fmt: skip
        # self time = own duration minus direct children: a parent span does not get blamed for its callees
        children: dict[str, float] = {}
        for sp in out:
            if sp["parent"]:
                children[sp["parent"]] = children.get(sp["parent"], 0.0) + sp["duration_ms"]
        for sp in out:
            sp["self_ms"] = round(max(0.0, sp["duration_ms"] - children.get(sp["id"], 0.0)), 1)
        return out

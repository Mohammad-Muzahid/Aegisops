from aegisops.api.v1 import performance

VIEWER = {"X-AegisOps-User": "guest", "X-AegisOps-Roles": "viewer"}


def test_no_results_yet(client, monkeypatch, tmp_path):
    monkeypatch.setattr(performance, "LATEST", tmp_path / "latest.json")
    assert client.get("/api/v1/performance/load-test", headers=VIEWER).json() is None


def test_returns_the_latest_run(client, monkeypatch, tmp_path):
    results = tmp_path / "latest.json"
    results.write_text('{"run_at": "2026-01-01T00:00:00Z", "users": 10, "duration_s": 60, "endpoints": [], '
                        '"totals": {"requests": 100, "rps": 1.6, "p50_ms": 10, "p95_ms": 20, "p99_ms": 30, '
                        '"error_rate": 0.0}}')  # fmt: skip
    monkeypatch.setattr(performance, "LATEST", results)
    body = client.get("/api/v1/performance/load-test", headers=VIEWER).json()
    assert body["users"] == 10
    assert body["totals"]["rps"] == 1.6

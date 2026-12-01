from aegisops_mcp.services import graphs, repository
from aegisops_mcp.services.cache import analysis
from aegisops_mcp.services.ts_index import index_js
from tests.conftest import SHOP


def test_structure_and_search(settings):
    s = repository.structure(SHOP.resolve(), settings)
    assert s["languages"]["Python"] >= 5
    assert "pyproject.toml" in s["key_files"]
    hits = repository.search(SHOP.resolve(), settings, "authenticate_user", suffix=".py")["matches"]
    assert {h["file"] for h in hits} >= {"shop/auth.py", "shop/api.py", "tests/test_auth.py"}


def test_symbols_routes_and_relative_imports(settings):
    a = analysis(SHOP.resolve(), settings)
    login = a.index.symbols["shop.api.login"]
    assert login.route == "POST /login"
    assert a.index.modules["shop.api"].imports["authenticate_user"] == "shop.auth.authenticate_user"
    assert a.index.symbols["shop.report.Report.render"].kind == "method"


def test_call_graph_resolves_imports_attributes_and_self(settings):
    g = analysis(SHOP.resolve(), settings).graphs.calls
    assert g.has_edge("shop.api.login", "shop.auth.authenticate_user")  # from .auth import …
    assert g.has_edge("shop.auth.authenticate_user", "shop.db.get_user")  # from shop import db; db.get_user()
    assert g.has_edge("shop.report.Report.build", "shop.report.Report.render")  # self.render()
    assert g.has_edge("tests.test_auth.test_unknown_password_is_refused", "shop.auth.authenticate_user")


def test_impact_of_changing_authenticate_user(settings):
    a = analysis(SHOP.resolve(), settings)
    r = graphs.impact(a.index, a.graphs, "authenticate_user")
    assert {c["name"] for c in r["direct_callers"]} == {
        "shop.api.login",
        "shop.auth.require_user",
        "tests.test_auth.test_unknown_password_is_refused",
    }
    assert {c["name"] for c in r["indirect_callers"]} == {"shop.api.orders"}
    assert {e["route"] for e in r["affected_endpoints"]} == {"POST /login", "GET /orders"}
    assert r["affected_tests"] == ["tests/test_auth.py"]
    assert "shop.auth" in r["affected_modules"]
    assert any("security-sensitive" in s for s in r["security_implications"])
    assert r["recommended_validation"][0] == "Run: pytest tests/test_auth.py"
    assert r["risk"] in ("medium", "high")


def test_impact_of_untested_code_says_so(settings):
    a = analysis(SHOP.resolve(), settings)
    r = graphs.impact(a.index, a.graphs, "Report.render")
    assert r["affected_tests"] == []
    assert "No test" in r["recommended_validation"][0]


def test_architecture_lists_endpoints(settings):
    a = analysis(SHOP.resolve(), settings)
    arch = graphs.architecture(a.index, a.graphs)
    assert {e["route"] for e in arch["endpoints"]} == {"POST /login", "GET /orders", "GET /health"}
    assert arch["import_cycles"] == []


def test_typescript_symbols_with_tree_sitter(settings):
    out = index_js(SHOP.resolve(), settings.max_files, settings.max_file_bytes)
    names = {(s["name"], s["kind"]) for s in out["symbols"]}
    assert {("loadOrders", "function"), ("formatPrice", "function"), ("Cart", "class"), ("total", "method")} <= names
    assert out["imports"]["web/app.ts"] == ["./client"]

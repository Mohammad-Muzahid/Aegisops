from aegisops_mcp.services import graphs, repository, testing
from aegisops_mcp.services.cache import analysis
from tests.conftest import SHOP, STOREFRONT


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


def _names(rows):
    return {r["name"] for r in rows}


def test_js_calls_follow_aliases_reexports_components_and_callbacks(settings):
    g = analysis(STOREFRONT.resolve(), settings).graphs.calls
    cart, total = "src.components.Cart.Cart", "src.lib.price.total"
    assert g.has_edge(cart, total)  # "@/lib" → export { total as grandTotal } from "./price"
    assert g.has_edge(cart, f"{cart}.save")  # onClick={save}
    assert g.has_edge("src.app.(shop).cart.page.Page", cart)  # <Cart />, default export of memo(…)
    assert g.has_edge("src.app.api.orders.route.GET", total)  # import * as lib


def test_commonjs_classes_and_express_routes(settings):
    a = analysis(STOREFRONT.resolve(), settings)
    g, route = a.graphs.calls, "server.app.GET /orders/:id"
    assert a.index.symbols[route].route == "GET /orders/:id"
    assert g.has_edge(route, "server.store.Store.load")  # const store = new Store()
    assert g.has_edge("server.store.Store.load", "server.store.Store.read")  # this.read()
    assert g.has_edge(route, "server.app.guard") and g.has_edge("server.app.guard", "server.store.audit")
    assert not [s for s in a.index.symbols.values() if s.route and "not-a-route" in s.route]  # a client call


def test_a_callback_does_not_hide_the_call_it_is_passed_to(settings):
    a = analysis(STOREFRONT.resolve(), settings)
    assert a.graphs.calls.has_edge("server.jobs.nightly", "server.jobs.pick")  # const first = pick((row) => …)
    assert a.graphs.calls.has_edge("server.jobs.nightly", "server.store.Store")  # await import("./store.js")
    assert "server.jobs.nightly.first" not in a.index.symbols


def test_js_impact_reaches_pages_routes_and_tests(settings):
    a = analysis(STOREFRONT.resolve(), settings)
    r = graphs.impact(a.index, a.graphs, "vat")
    assert {e["route"] for e in r["affected_endpoints"]} == {"PAGE /cart", "GET /api/orders"}
    assert r["affected_tests"] == ["src/lib/price.test.ts"]
    assert r["recommended_validation"][0] == "Run: npx vitest run src/lib/price.test.ts"
    changed = testing.impacted_tests(a.index, a.graphs, ["src/lib/price.ts", "server/store.js", "README.md"])
    assert [t["file"] for t in changed["tests"]] == ["src/lib/price.test.ts"]
    assert changed["untested_changes"] == ["server/store.js"]


def test_unknown_names_stay_unresolved(settings):
    a = analysis(STOREFRONT.resolve(), settings)
    assert a.graphs.unresolved > 0  # fetch, Response.json, res.json, express …
    assert all(not t.startswith("react") for _, t in a.graphs.calls.edges)

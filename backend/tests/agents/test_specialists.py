from aegisops.a2a.messages import MessageBus
from aegisops.agents.base import AgentContext
from aegisops.agents.database.agent import DatabaseAgent
from aegisops.agents.it_ops.agent import ItOpsAgent
from aegisops.agents.security.agent import SecurityAgent
from aegisops.agents.software_engineering.agent import SoftwareEngineeringAgent
from aegisops.agents.supervisor.agent import SupervisorAgent, classify
from aegisops.domain.enums import StatementKind
from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.router import ModelRouter
from aegisops.memory.embeddings import HashEmbedder
from aegisops.memory.long_term import MemoryLongTerm
from aegisops.orchestration.guardrails import Limits
from aegisops.orchestration.state import IncidentState
from tests.agents.fakes import DB_EXHAUSTION, FakeGateway

AGENTS = {"supervisor", "it_ops", "software_engineering", "security", "database", "rca"}


def ctx(answers=DB_EXHAUSTION, llm=None, memory=None, deny=None):
    def answer(request):
        ids = [
            ln.split("]")[0].strip("[") for ln in request.messages[0]["content"].splitlines() if ln.startswith("[E-")
        ]
        return {
            "statements": [
                {
                    "kind": "observation",
                    "statement": "Pool at its limit while errors rose",
                    "confidence": 0.9,
                    "evidence_ids": ids[:2],
                },
                {
                    "kind": "fact",
                    "statement": "Made-up claim citing nothing real",
                    "confidence": 0.95,
                    "evidence_ids": ["E-fake-000"],
                },
            ]
        }

    router = ModelRouter({"fake": llm or FakeProvider(answer)}, "fake:s", "fake:r")
    return AgentContext(
        tools=FakeGateway(answers, deny), llm=router, bus=MessageBus(AGENTS), limits=Limits(), memory=memory
    )


def state(**kw):
    return IncidentState(
        incident_id="INC-0001",
        description="Payment API returning HTTP 500 errors",
        affected_services=["payment-service"],
        **kw,
    )


def test_classification_is_deterministic():
    assert classify("Payment API returning HTTP 500 errors") == "availability"
    assert classify("checkout very slow, p95 doubled") == "performance"
    assert classify("suspicious login attempts from one IP") == "security"
    assert classify("new release of user-service broke login") == "deployment"


async def test_supervisor_plans_and_brings_history_as_retrieved_knowledge():
    mem = MemoryLongTerm(HashEmbedder())
    await mem.remember(
        "INC-0042", "payment api http 500 errors pool exhausted", "database_connection_exhaustion", "raised pool"
    )
    c = ctx(memory=mem)
    r = await SupervisorAgent().run(state(), c)
    assert r.updates["classification"] == "availability"
    assert r.updates["plan"][0] == "it_ops" and r.updates["iterations"] == 1
    assert r.evidence[0].live is False and r.evidence[0].signals == ["history:database_connection_exhaustion"]
    assert {m.recipient for m in c.bus.log} == set(r.updates["plan"])


async def test_it_ops_collects_detects_and_grounds():
    c = ctx()
    r = await ItOpsAgent().run(state(), c)
    signals = {s for e in r.evidence for s in e.signals}
    assert {"error_rate_high", "latency_high", "db_pool_exhausted", "timeouts", "bottleneck:postgres"} <= signals
    det = [f for f in r.findings if f.statement.startswith("Signal detected")]
    assert all(f.evidence_ids for f in det)
    invented = next(f for f in r.findings if f.statement.startswith("Made-up"))
    assert invented.kind is StatementKind.HYPOTHESIS and invented.confidence <= 0.4 and invented.evidence_ids == []
    assert r.tool_calls == 4


async def test_database_agent_sees_exhaustion():
    r = await DatabaseAgent().run(state(), ctx())
    assert {"db_pool_exhausted", "db_connections_waiting"} <= {s for e in r.evidence for s in e.signals}


async def test_software_agent_reports_no_recent_deploy():
    r = await SoftwareEngineeringAgent().run(state(), ctx())
    assert r.evidence[0].signals == []
    assert "0 deployment(s)" in r.evidence[0].summary


async def test_security_agent_finds_nothing_suspicious_here():
    r = await SecurityAgent().run(state(), ctx())
    assert r.evidence[0].signals == []


async def test_missing_tools_and_model_still_give_deterministic_results():
    class Down:
        name = "fake"

        def available(self):
            return True

        async def complete(self, model, request):
            from aegisops.llm.base import LLMUnavailable

            raise LLMUnavailable("no model")

    c = ctx(llm=Down(), deny={"traces_slowest"})
    r = await ItOpsAgent().run(state(), c)
    assert any("traces_slowest unavailable" in e.summary for e in r.evidence)
    assert any(f.statement == "Signal detected: db_pool_exhausted" for f in r.findings)
    assert "deterministic findings only" in c.bus.log[-1].payload["note"]


def test_scoring_prefers_strong_evidence_over_a_few_weak_signals():
    from aegisops.agents.catalog import score

    signals = {
        "db_pool_exhausted",
        "db_connections_waiting",
        "db_transactions_held_open",
        "error_rate_high",
        "timeouts",
        "auth_failures_logged",
        "dependency_timeout",
    }
    ranked = [c.name for c, _, _ in score(signals)]
    assert ranked[0] == "database_connection_exhaustion"
    assert "authentication_failure" not in ranked  # background login failures are not an auth outage


async def test_remediation_targets_the_service_with_the_defining_signal():
    from aegisops.agents.remediation.agent import RemediationAgent
    from aegisops.orchestration.state import Evidence, RootCauseCandidate

    s = state(
        evidence=[
            Evidence(
                id="E1",
                source="metrics",
                tool="t",
                summary="gw",
                data={"service": "api-gateway"},
                signals=["error_rate_high"],
            ),
            Evidence(
                id="E2",
                source="metrics",
                tool="t",
                summary="pay",
                data={"service": "payment-service"},
                signals=["db_pool_exhausted"],
            ),
        ],
        root_cause_candidates=[
            RootCauseCandidate(cause="database_connection_exhaustion", explanation="x", confidence=0.9)
        ],
        confidence=0.9,
    )
    plan = (await RemediationAgent().run(s, ctx())).updates["remediation_plan"]
    assert [(x.action, x.target) for x in plan.steps] == [
        ("clear_fault", "payment-service"),
        ("restart_service", "payment-service"),
    ]
    assert plan.risk == "medium"  # modification during a medium-severity incident


def test_auth_outage_vs_brute_force():
    from aegisops.agents import signals

    many = {f"10.0.0.{i}": 30 for i in range(10)}
    assert signals.from_security({"auth_failures_by_ip": many, "requests_by_ip": {k: 100 for k in many}}) == [
        "auth_failure_rate_high"
    ]
    attack = {"203.0.113.66": 400, "10.0.0.1": 3}
    assert (
        signals.from_security(
            {"auth_failures_by_ip": attack, "requests_by_ip": {"203.0.113.66": 400, "10.0.0.1": 500}}
        )[0]
        == "brute_force_suspected"
    )

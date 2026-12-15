"""Supervisor Agent: classifies the incident, decides which specialists to involve, starts each round.

Deterministic: classification by keywords and affected services; every specialist is involved unless the
classification makes one irrelevant. Past similar incidents (long-term memory) are attached as retrieved
knowledge, not as live evidence. Does not: collect live evidence or decide the root cause.
"""

import re

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector, optional
from aegisops.orchestration.state import IncidentState

CLASSES: list[tuple[str, re.Pattern[str]]] = [
    (
        "security",
        re.compile(
            r"attack|suspicious|brute|breach|unauthori[sz]ed|vulnerab|cve|intrusion|ddos|security|"
            r"invalid tokens?|logged out|login attempts?|credential",
            re.I,
        ),
    ),
    (
        "deployment",
        re.compile(r"deploy|release|rollout|new version|config(uration)? change|refactor|since (the )?\d+\.\d+", re.I),
    ),
    ("database", re.compile(r"database|\bdb\b|postgres|sql|connection pool|query", re.I)),
    ("capacity", re.compile(r"memory|\bcpu\b|\bdisk\b|\boom\b|out-of-memory|out of memory|capacity|no space", re.I)),
    ("performance", re.compile(r"slow|latency|time ?outs?|timed? out|\bhangs?\b|p95|p99|degraded", re.I)),
    ("availability", re.compile(r"\bdown\b|unavailable|\b5\d\d\b|errors?|failing|fail|crash", re.I)),
]
PLAN = {
    "security": ["security", "it_ops", "software_engineering"],
    "deployment": ["software_engineering", "it_ops", "database"],
    "database": ["database", "it_ops", "software_engineering"],
    "performance": ["it_ops", "database", "software_engineering"],
    "availability": ["it_ops", "database", "software_engineering", "security"],
    "capacity": ["it_ops", "database"],
}
ALL = ["it_ops", "software_engineering", "security", "database"]


def classify(text: str) -> str:
    """The class with the most keyword hits. Generic failure words (error, fail, crash) count half, so a specific
    cue such as "out of memory" wins over "payments fail"; ties go to the earlier, more specific class."""
    best, hits = "unknown", 0.0
    for name, rx in CLASSES:
        n = len(rx.findall(text)) * (0.5 if name == "availability" else 1.0)
        if n > hits:
            best, hits = name, n
    return best


class SupervisorAgent:
    name = "supervisor"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        classification = state.classification or classify(state.description)
        # a second round (validation failed) involves everyone: the first picture was incomplete
        plan = ALL if state.iterations >= 1 else PLAN.get(classification, ALL)
        col = Collector(self.name, ctx)
        if ctx.memory is not None and state.iterations == 0:
            for past in await optional(ctx.memory.similar(state.description, k=3)):
                col.add(
                    "history",
                    "long_term_memory",
                    f"Similar past incident {past.incident_id} (similarity {past.similarity}): root cause "
                    f"{past.root_cause}; resolved by {past.resolution}",
                    {"incident_id": past.incident_id},
                    [f"history:{past.root_cause}"],
                    live=False,
                )
        messages = [
            ctx.bus.send(
                AgentMessage(
                    sender=self.name,
                    recipient=agent,
                    message_type=MessageType.TASK,
                    payload={"incident_id": state.incident_id, "round": state.iterations + 1},
                )
            )
            for agent in plan
        ]
        return AgentResult(
            evidence=col.evidence,
            messages=messages,
            updates={"classification": classification, "plan": plan, "iterations": state.iterations + 1},
        )

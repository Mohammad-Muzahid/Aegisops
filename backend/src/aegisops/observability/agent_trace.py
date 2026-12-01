"""Agent observability in Langfuse: one trace per investigation, a span per agent step and tool call, a
generation per model call with tokens and cost, and evaluation scores.

Active only when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST are set; otherwise every
function is a cheap no-op, so the platform runs the same with or without Langfuse.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_client: Any = None


def enabled() -> bool:
    return all(os.environ.get(k) for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST"))


def client() -> Any:
    global _client  # noqa: PLW0603
    if _client is None and enabled():
        from langfuse import Langfuse  # noqa: PLC0415

        _client = Langfuse(environment=os.environ.get("AEGISOPS_ENVIRONMENT", "development"))
    return _client


@contextmanager
def observe(name: str, as_type: str = "span", **fields: Any) -> Iterator[Any]:
    """`with observe("rca", as_type="agent", input=...) as obs: obs.update(output=...)` — no-op without Langfuse."""
    c = client()
    if c is None:
        yield _Null()
        return
    with c.start_as_current_observation(name=name, as_type=as_type, **fields) as obs:
        yield obs


def score(name: str, value: float, trace_id: str | None = None, comment: str | None = None) -> None:
    c = client()
    if c is not None:
        c.create_score(name=name, value=value, trace_id=trace_id, comment=comment)


def flush() -> None:
    c = client()
    if c is not None:
        c.flush()


class _Null:
    def update(self, **_: Any) -> None:
        return None

    @property
    def trace_id(self) -> None:
        return None

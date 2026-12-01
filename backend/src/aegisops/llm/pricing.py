"""Model prices in US dollars per million tokens (input, output).

Claude prices are Anthropic's first-party rates (cached 2026-10-06). Local Ollama models cost nothing per
token. Other providers' prices change often: set them in AEGISOPS_PRICES as JSON, e.g.
{"openai:gpt-x": [1.25, 10]}. A model without a price reports cost as unknown instead of a guess.
"""

import json
import os

PRICES: dict[str, tuple[float, float]] = {
    "anthropic:claude-opus-5-5": (4.00, 20.00),
    "anthropic:claude-sonnet-5-5": (2.00, 10.00),
    "anthropic:claude-haiku-5-5": (0.10, 0.50),
    "anthropic:claude-fable-5-1": (10.00, 50.00),
}


def price(provider: str, model: str) -> tuple[float, float] | None:
    if provider in ("ollama", "fake"):
        return (0.0, 0.0)
    extra = json.loads(os.environ.get("AEGISOPS_PRICES", "{}") or "{}")
    key = f"{provider}:{model}"
    if key in extra:
        pin, pout = extra[key]
        return float(pin), float(pout)
    return PRICES.get(key)


def cost(provider: str, model: str, tokens_in: int, tokens_out: int) -> float | None:
    p = price(provider, model)
    return None if p is None else round((tokens_in * p[0] + tokens_out * p[1]) / 1_000_000, 6)

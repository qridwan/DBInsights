"""USD cost estimation for `Usage` (`provider.py`). Token counts are hard facts read back from
the API; prices are external, time-varying data this module does not assert on its own
authority — they come from `pricing.json`, which you edit and verify, not from a hardcoded
table in source. A model missing from that file reports its token counts with no dollar
estimate: reporting a stale or guessed price is worse than reporting none.

Cache tokens (`Usage.cache_read_tokens`/`cache_write_tokens`, from Anthropic's prompt caching)
fall back to the full input rate when `pricing.json` gives no discounted rate for them — that is
an upper bound, not a guess: it is what the tokens would cost with no discount at all, so the
estimate never *under*-reports spend just because a discount rate hasn't been filled in yet.
"""

import json
from pathlib import Path

from .provider import Usage

PRICING_FILE = Path(__file__).resolve().parent / "pricing.json"


class Rate:
    __slots__ = ("input", "output", "cache_read", "cache_write")

    def __init__(
        self,
        input: float,
        output: float,
        cache_read: float | None = None,
        cache_write: float | None = None,
    ) -> None:
        self.input = input
        self.output = output
        self.cache_read = input if cache_read is None else cache_read
        self.cache_write = input if cache_write is None else cache_write


Rates = dict[str, Rate]


def load_pricing(path: Path = PRICING_FILE) -> Rates:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    rates: Rates = {}
    for name, value in raw.items():
        if isinstance(value, dict) and "inputPerMillion" in value and "outputPerMillion" in value:
            rates[name] = Rate(
                value["inputPerMillion"],
                value["outputPerMillion"],
                value.get("cacheReadPerMillion"),
                value.get("cacheWritePerMillion"),
            )
    return rates


def estimate_cost_usd(model: str, usage: Usage, pricing: Rates | None = None) -> float | None:
    """None means "no verified rate for this model", not "zero cost"."""
    rate = (pricing if pricing is not None else load_pricing()).get(model)
    if rate is None:
        return None
    return (
        usage.input_tokens * rate.input
        + usage.output_tokens * rate.output
        + usage.cache_read_tokens * rate.cache_read
        + usage.cache_write_tokens * rate.cache_write
    ) / 1_000_000


def summarize(label: str, model: str, usage: Usage, pricing: Rates | None = None) -> str:
    """One log line: calls, tokens (including cache activity), and a cost estimate when a rate
    is on file."""
    cost = estimate_cost_usd(model, usage, pricing)
    cost_text = f"${cost:.4f}" if cost is not None else "cost unknown (no rate in pricing.json)"
    cache_text = (
        f", {usage.cache_read_tokens} cache-read / {usage.cache_write_tokens} cache-write"
        if usage.cache_read_tokens or usage.cache_write_tokens
        else ""
    )
    return (
        f"{label} ({model}): {usage.calls} calls, {usage.input_tokens} in / "
        f"{usage.output_tokens} out tokens{cache_text}, {cost_text}"
    )

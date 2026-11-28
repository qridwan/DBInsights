"""Model access behind a one-method interface.

Deliberately independent of `api/explain/llm.py`, which has the same shape: `analyzers/` must
not import from `api/` (the dependency runs the other way — `api/explain` already imports
`analyzers.finding`). The duplication is one small protocol and one small class; keeping the
direction clean is worth it.

Two implementations (M9.6, DESIGN.md): `AnthropicProvider` and `DeepSeekProvider`. Neither
`pipeline.py` nor `prompt.py` knows or cares which one it is holding — that is the actual claim
M9.6 exists to test. Each role (Discoverer, Verifier) can be configured with a different
provider; nothing requires them to match. Both SDKs/clients are imported lazily so the rest of
this package, and every test, runs without either installed or an API key set.
"""

import os
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5"
ANTHROPIC_MAX_TOKENS = 1024

DEEPSEEK_DEFAULT_MODEL = "deepseek-chat"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MAX_TOKENS = 1024


@dataclass(frozen=True)
class Usage:
    """Cumulative token spend for one `Provider` instance — a hard fact read back from the
    API's own response, never estimated. `pricing.py` turns this into a dollar figure, which is
    a separate, external, time-varying number this class makes no claim about.

    `cache_read_tokens`/`cache_write_tokens` are Anthropic's prompt-caching accounting (DESIGN.md):
    the Discoverer/Verifier system prompt is identical on every call, so after the first call
    within the cache's TTL, that prompt's tokens are billed at a steep discount instead of the
    full input rate. Zero for providers/responses that don't report it — not an error, just
    "nothing cached on this call."
    """

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.calls + other.calls,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )


@runtime_checkable
class Provider(Protocol):
    #: Identifies the model; distinguishes logged/audited runs by model.
    name: str

    def complete(self, system: str, user: str) -> str: ...


class AnthropicProvider:
    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        try:
            import anthropic
        except ImportError as error:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "Approach D's Anthropic client needs the `explain` extra: `uv sync --extra explain`"
            ) from error
        self.name = model or os.environ.get("DBINSIGHT_LLM_SCAN_MODEL", ANTHROPIC_DEFAULT_MODEL)
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            # Without this, a missing key reaches the SDK as `Authorization: Bearer ` (empty)
            # and fails deep in the HTTP transport as a confusing `LocalProtocolError`, not here
            # where the real cause — and the exact variable to set — is obvious (M9.7: the
            # dashboard's "Run AI scan" lets you choose this provider explicitly, unlike the
            # explain layer, which only ever picks one that already has a key).
            raise RuntimeError("AnthropicProvider needs an API key: set ANTHROPIC_API_KEY")
        self._client = anthropic.Anthropic(api_key=key)
        self.usage = Usage()

    def complete(self, system: str, user: str) -> str:
        # cache_control marks the system prompt cacheable: it is byte-identical on every
        # Discoverer (or every Verifier) call this provider makes, so Anthropic's prompt cache
        # turns every call after the first within its TTL into a steep discount on those tokens
        # instead of full price — the actual mechanism behind DESIGN.md's cost-reduction claim,
        # not just this package's own result cache (cache.py).
        #
        # No `temperature` here, unlike DeepSeekProvider below: the current API this SDK talks
        # to does not accept it at all (`Messages.create()` raises a TypeError if you try) — not
        # a choice, a constraint of this model generation. DESIGN.md's fingerprint strategy
        # already treats "the model's own wording is never reproducible" as a given because of
        # exactly this.
        reply = self._client.messages.create(
            model=self.name,
            max_tokens=ANTHROPIC_MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
        )
        self.usage += Usage(
            calls=1,
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
            cache_read_tokens=getattr(reply.usage, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(reply.usage, "cache_creation_input_tokens", 0) or 0,
        )
        return "".join(block.text for block in reply.content if block.type == "text")


class DeepSeekProvider:
    """DeepSeek's API is OpenAI-compatible chat completions over plain HTTPS, so this needs only
    an HTTP client (`httpx`, already a project dependency elsewhere), not a dedicated SDK."""

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        try:
            import httpx
        except ImportError as error:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "Approach D's DeepSeek client needs the `deepseek` extra: "
                "`uv sync --extra deepseek`"
            ) from error
        self.name = model or os.environ.get("DBINSIGHT_LLM_DEEPSEEK_MODEL", DEEPSEEK_DEFAULT_MODEL)
        key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise RuntimeError("DeepSeekProvider needs an API key: set DEEPSEEK_API_KEY")
        self._client = httpx.Client(
            base_url=DEEPSEEK_BASE_URL, headers={"Authorization": f"Bearer {key}"}, timeout=60.0
        )
        self.usage = Usage()

    def complete(self, system: str, user: str) -> str:
        response = self._client.post(
            "/chat/completions",
            json={
                "model": self.name,
                "temperature": 0,
                "max_tokens": DEEPSEEK_MAX_TOKENS,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        response.raise_for_status()
        data = response.json()
        tokens = data.get("usage", {})
        self.usage += Usage(1, tokens.get("prompt_tokens", 0), tokens.get("completion_tokens", 0))
        return data["choices"][0]["message"]["content"]


#: Name -> constructor, for CLIs that let each role (Discoverer, Verifier) pick its provider
#: independently (M9.6).
BY_NAME: dict[str, type[Provider]] = {
    "anthropic": AnthropicProvider,
    "deepseek": DeepSeekProvider,
}


def build_provider(name: str) -> Provider:
    try:
        return BY_NAME[name]()
    except KeyError:
        raise ValueError(f"unknown provider {name!r}; choose one of {sorted(BY_NAME)}") from None

"""The model behind the explanation layer, behind a one-method interface.

The layer only needs `complete(system, user) -> text`. Each client's SDK/HTTP library is
imported lazily so the rest of the service (and every test) runs without it installed or an API
key set. Two implementations, picked by whichever key is actually configured (`app.py`'s
`_explainer`) — the same "ask only for what you have" idea as Approach D's `Provider` registry
(`analyzers/llm/provider.py`), kept as a separate, smaller pair here rather than importing that
one directly, so this layer's own model-version env var (`DBINSIGHT_EXPLAIN_MODEL`) and cache
versioning stay independent of Approach D's.
"""

import os
from typing import Protocol

ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5"
ANTHROPIC_MAX_TOKENS = 1024

DEEPSEEK_DEFAULT_MODEL = "deepseek-chat"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MAX_TOKENS = 1024


class LLM(Protocol):
    #: Identifies the model in the cache version: a different model invalidates cached text.
    name: str

    def complete(self, system: str, user: str) -> str: ...


class AnthropicLLM:
    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        try:
            import anthropic
        except ImportError as error:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "the explanation layer's Anthropic client needs the `explain` extra: "
                "`uv sync --extra explain`"
            ) from error
        self.name = model or os.environ.get("DBINSIGHT_EXPLAIN_MODEL", ANTHROPIC_DEFAULT_MODEL)
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("AnthropicLLM needs an API key: set ANTHROPIC_API_KEY")
        self._client = anthropic.Anthropic(api_key=key)

    def complete(self, system: str, user: str) -> str:
        reply = self._client.messages.create(
            model=self.name,
            max_tokens=ANTHROPIC_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in reply.content if block.type == "text")


class DeepSeekLLM:
    """DeepSeek's API is OpenAI-compatible chat completions over plain HTTPS, so this needs
    only an HTTP client (`httpx`), not a dedicated SDK — same reasoning as
    `analyzers/llm/provider.py`'s `DeepSeekProvider`."""

    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        try:
            import httpx
        except ImportError as error:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "the explanation layer's DeepSeek client needs the `deepseek` extra: "
                "`uv sync --extra deepseek`"
            ) from error
        self.name = model or os.environ.get("DBINSIGHT_EXPLAIN_MODEL", DEEPSEEK_DEFAULT_MODEL)
        key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise RuntimeError("DeepSeekLLM needs an API key: set DEEPSEEK_API_KEY")
        self._client = httpx.Client(
            base_url=DEEPSEEK_BASE_URL, headers={"Authorization": f"Bearer {key}"}, timeout=60.0
        )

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
        return response.json()["choices"][0]["message"]["content"]

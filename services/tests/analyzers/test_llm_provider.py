"""Neither real provider is ever called in tests (the same as api/explain/llm.py's AnthropicLLM)
— but M9.6's actual claim, that `pipeline.py` neither knows nor cares which `Provider` it holds,
is tested here directly rather than left as an assertion in prose."""

import os
from unittest.mock import patch

import pytest

from analyzers.llm.provider import AnthropicProvider, DeepSeekProvider, Provider


def test_without_the_anthropic_sdk_installed_construction_fails_with_a_clear_message():
    try:
        import anthropic  # noqa: F401
    except ImportError:
        pass
    else:
        pytest.skip("anthropic is installed in this environment")
    with pytest.raises(RuntimeError, match="explain.*extra"):
        AnthropicProvider()


def test_deepseek_without_an_api_key_fails_with_a_clear_message_not_a_bare_request_error():
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
            DeepSeekProvider()


def test_deepseek_constructs_once_a_key_is_given():
    provider = DeepSeekProvider(api_key="sk-test", model="deepseek-chat")
    assert provider.name == "deepseek-chat"


def test_deepseek_picks_up_the_model_env_var_like_anthropic_does():
    with patch.dict(os.environ, {"DBINSIGHT_LLM_DEEPSEEK_MODEL": "deepseek-reasoner"}):
        provider = DeepSeekProvider(api_key="sk-test")
    assert provider.name == "deepseek-reasoner"


def test_a_constructed_deepseek_provider_satisfies_the_provider_protocol():
    # The actual M9.6 claim: nothing in pipeline.py/prompt.py is Anthropic-shaped. A provider
    # only needs `.name` and `.complete(system, user) -> str` — this is that check, not prose.
    provider = DeepSeekProvider(api_key="sk-test")
    assert isinstance(provider, Provider)


def test_two_providers_can_be_mixed_discoverer_and_verifier_without_either_knowing():
    from analyzers.llm.pipeline import run
    from analyzers.llm.window import CodeWindow

    class OneShotProvider:
        def __init__(self, reply: str) -> None:
            self.name = "one-shot"
            self._reply = reply

        def complete(self, system: str, user: str) -> str:
            return self._reply

    import json

    match = json.dumps(
        {"matches": True, "rule_id": "MISSING_PAGINATION", "reasoning": "r", "cited_span": "c"}
    )
    confirm = json.dumps({"confirmed": True, "downgrade": False, "reasoning": "r"})
    window = CodeWindow(
        file="a.ts",
        start_line=1,
        end_line=1,
        enclosing_function="f",
        call_text="db.user.findMany()",
        window_text="db.user.findMany()",
    )
    # Two unrelated Provider implementations, one per role — neither `run()` nor either provider
    # needs to know what the other one is.
    result = run(OneShotProvider(match), OneShotProvider(confirm), window)
    assert result.finding is not None


def test_anthropic_without_an_api_key_fails_with_a_clear_message_not_a_bare_network_error(
    monkeypatch,
):
    pytest.importorskip("anthropic", reason="only meaningful with the SDK installed")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider(api_key=None)


def test_anthropic_rejects_an_empty_string_key_the_same_as_a_missing_one(monkeypatch):
    pytest.importorskip("anthropic", reason="only meaningful with the SDK installed")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider()

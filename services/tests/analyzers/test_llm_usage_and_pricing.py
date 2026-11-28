"""Token usage (a hard fact read back from the API) and cost estimation (external, time-varying
data from pricing.json, never guessed in code) — mocked at the SDK/HTTP boundary, no network."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from analyzers.llm.pricing import Rate, estimate_cost_usd, load_pricing
from analyzers.llm.provider import AnthropicProvider, DeepSeekProvider, Usage


def test_usage_accumulates_across_calls():
    total = Usage()
    for calls, inp, out in [(1, 10, 20), (1, 5, 7)]:
        total += Usage(calls, inp, out)
    assert total == Usage(calls=2, input_tokens=15, output_tokens=27)


def test_anthropic_provider_accumulates_usage_from_the_sdks_own_response():
    provider = AnthropicProvider.__new__(AnthropicProvider)  # skip __init__'s SDK import/connect
    provider.name = "claude-sonnet-5"
    provider.usage = Usage()
    fake_reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello")],
        usage=SimpleNamespace(input_tokens=100, output_tokens=20),
    )
    provider._client = SimpleNamespace(
        messages=SimpleNamespace(create=MagicMock(return_value=fake_reply))
    )

    text = provider.complete("sys", "user")

    assert text == "hello"
    assert provider.usage == Usage(calls=1, input_tokens=100, output_tokens=20)

    provider.complete("sys", "user2")
    assert provider.usage == Usage(calls=2, input_tokens=200, output_tokens=40)


def test_anthropic_sends_the_system_prompt_as_a_cacheable_block():
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider.name = "claude-sonnet-5"
    provider.usage = Usage()
    fake_reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello")],
        usage=SimpleNamespace(input_tokens=100, output_tokens=20),
    )
    create = MagicMock(return_value=fake_reply)
    provider._client = SimpleNamespace(messages=SimpleNamespace(create=create))

    provider.complete("system text", "user text")

    kwargs = create.call_args.kwargs
    assert kwargs["system"] == [
        {"type": "text", "text": "system text", "cache_control": {"type": "ephemeral"}}
    ]


def test_anthropic_tracks_cache_read_and_write_tokens_when_reported():
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider.name = "claude-sonnet-5"
    provider.usage = Usage()
    fake_reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello")],
        usage=SimpleNamespace(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=900,
            cache_creation_input_tokens=50,
        ),
    )
    provider._client = SimpleNamespace(
        messages=SimpleNamespace(create=MagicMock(return_value=fake_reply))
    )

    provider.complete("sys", "user")

    assert provider.usage == Usage(
        calls=1, input_tokens=10, output_tokens=5, cache_read_tokens=900, cache_write_tokens=50
    )


def test_anthropic_tolerates_a_response_with_no_cache_fields_at_all():
    provider = AnthropicProvider.__new__(AnthropicProvider)
    provider.name = "claude-sonnet-5"
    provider.usage = Usage()
    fake_reply = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello")],
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),  # no cache_* attributes
    )
    provider._client = SimpleNamespace(
        messages=SimpleNamespace(create=MagicMock(return_value=fake_reply))
    )

    provider.complete("sys", "user")
    assert provider.usage == Usage(calls=1, input_tokens=10, output_tokens=5)


def test_deepseek_provider_accumulates_usage_from_the_json_response():
    provider = DeepSeekProvider.__new__(DeepSeekProvider)
    provider.name = "deepseek-chat"
    provider.usage = Usage()
    fake_response = MagicMock()
    fake_response.raise_for_status.return_value = None
    fake_response.json.return_value = {
        "choices": [{"message": {"content": "hi"}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 10},
    }
    provider._client = SimpleNamespace(post=MagicMock(return_value=fake_response))

    text = provider.complete("sys", "user")

    assert text == "hi"
    assert provider.usage == Usage(calls=1, input_tokens=50, output_tokens=10)


def test_deepseek_tolerates_a_response_with_no_usage_field():
    provider = DeepSeekProvider.__new__(DeepSeekProvider)
    provider.name = "deepseek-chat"
    provider.usage = Usage()
    fake_response = MagicMock()
    fake_response.raise_for_status.return_value = None
    fake_response.json.return_value = {"choices": [{"message": {"content": "hi"}}]}
    provider._client = SimpleNamespace(post=MagicMock(return_value=fake_response))

    provider.complete("sys", "user")
    assert provider.usage == Usage(calls=1, input_tokens=0, output_tokens=0)


def test_cost_is_estimated_from_a_given_rate_table():
    rates = {"my-model": Rate(input=3.0, output=15.0)}
    usage = Usage(calls=1, input_tokens=1_000_000, output_tokens=500_000)
    assert estimate_cost_usd("my-model", usage, rates) == 3.0 + 7.5


def test_an_unlisted_model_reports_no_cost_rather_than_a_guess():
    assert estimate_cost_usd("totally-unknown-model", Usage(1, 100, 100), {}) is None


def test_cache_tokens_default_to_the_input_rate_when_no_discount_is_given():
    rates = {"my-model": Rate(input=2.0, output=10.0)}  # no cache rates supplied
    usage = Usage(calls=1, cache_read_tokens=1_000_000, cache_write_tokens=1_000_000)
    assert estimate_cost_usd("my-model", usage, rates) == 2.0 + 2.0  # both at the input rate


def test_cache_tokens_use_their_own_rate_when_one_is_given():
    rates = {"my-model": Rate(input=2.0, output=10.0, cache_read=0.2, cache_write=2.5)}
    usage = Usage(calls=1, cache_read_tokens=1_000_000, cache_write_tokens=1_000_000)
    assert estimate_cost_usd("my-model", usage, rates) == 0.2 + 2.5


def test_the_shipped_pricing_file_loads_and_ignores_non_model_keys(tmp_path):
    path = tmp_path / "pricing.json"
    path.write_text(
        json.dumps(
            {
                "_comment": "not a model",
                "_asOf": "2026-11",
                "some-model": {"inputPerMillion": 1.0, "outputPerMillion": 2.0},
            }
        )
    )
    rates = load_pricing(path)
    assert set(rates) == {"some-model"}
    assert (rates["some-model"].input, rates["some-model"].output) == (1.0, 2.0)


def test_a_missing_pricing_file_loads_as_empty_not_an_error(tmp_path):
    assert load_pricing(tmp_path / "does-not-exist.json") == {}

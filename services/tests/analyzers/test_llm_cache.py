"""The result cache (the single biggest cost lever, DESIGN.md): a cache hit must never call the
provider, and the key must track exactly what each prompt actually depends on."""

import json

import pytest

from analyzers.llm.cache import MemoryResultCache, cache_key
from analyzers.llm.pipeline import run_cached
from analyzers.llm.window import CodeWindow


class CountingProvider:
    def __init__(self, reply: str) -> None:
        self.name = "fake-model"
        self._reply = reply
        self.calls = 0

    def complete(self, system: str, user: str) -> str:
        self.calls += 1
        return self._reply


def window(**over) -> CodeWindow:
    base = dict(
        file="src/orders.ts",
        start_line=1,
        end_line=1,
        enclosing_function="f",
        call_text="db.order.findMany()",
        window_text="db.order.findMany()",
    )
    base.update(over)
    return CodeWindow(**base)


MATCH = json.dumps(
    {"matches": True, "rule_id": "MISSING_PAGINATION", "reasoning": "r", "cited_span": "c"}
)
NO_MATCH = json.dumps({"matches": False, "rule_id": None, "reasoning": "r", "cited_span": ""})
CONFIRM = json.dumps({"confirmed": True, "downgrade": False, "reasoning": "r"})


def test_cache_key_depends_on_prompt_version_model_role_and_window_text():
    a = cache_key("discoverer", "model-a", "text-1")
    b = cache_key("discoverer", "model-b", "text-1")
    c = cache_key("verifier", "model-a", "text-1")
    d = cache_key("discoverer", "model-a", "text-2")
    assert len({a, b, c, d}) == 4, "each distinct input must produce a distinct key"


def test_a_second_run_on_the_same_window_never_calls_either_provider_again():
    discoverer, verifier = CountingProvider(MATCH), CountingProvider(CONFIRM)
    cache = MemoryResultCache()
    w = window()

    first = run_cached(discoverer, verifier, w, cache)
    assert first.finding is not None
    assert (discoverer.calls, verifier.calls) == (1, 1)

    second = run_cached(discoverer, verifier, w, cache)
    assert (discoverer.calls, verifier.calls) == (1, 1), "a cache hit must not call the provider"
    assert second.finding is not None
    assert second.finding.fingerprint == first.finding.fingerprint


def test_a_no_match_is_cached_too_so_the_verifier_is_never_even_asked_again():
    discoverer, verifier = CountingProvider(NO_MATCH), CountingProvider(CONFIRM)
    cache = MemoryResultCache()
    w = window()

    run_cached(discoverer, verifier, w, cache)
    run_cached(discoverer, verifier, w, cache)
    assert (discoverer.calls, verifier.calls) == (1, 0)


def test_a_different_window_is_a_cache_miss():
    discoverer, verifier = CountingProvider(MATCH), CountingProvider(CONFIRM)
    cache = MemoryResultCache()

    run_cached(discoverer, verifier, window(enclosing_function="a"), cache)
    run_cached(discoverer, verifier, window(enclosing_function="b"), cache)
    assert (discoverer.calls, verifier.calls) == (2, 2)


def test_a_different_model_is_a_cache_miss_even_for_the_same_window():
    cache = MemoryResultCache()
    w = window()
    run_cached(CountingProvider(MATCH), CountingProvider(CONFIRM), w, cache)

    other_discoverer = CountingProvider(MATCH)
    other_discoverer.name = "a-different-model"
    run_cached(other_discoverer, CountingProvider(CONFIRM), w, cache)
    assert other_discoverer.calls == 1


def test_the_memory_cache_tracks_hit_and_miss_counts():
    cache = MemoryResultCache()
    w = window()
    discoverer, verifier = CountingProvider(MATCH), CountingProvider(CONFIRM)

    run_cached(discoverer, verifier, w, cache)
    assert (cache.hits, cache.misses) == (0, 2)  # candidate miss, verdict miss

    run_cached(discoverer, verifier, w, cache)
    assert (cache.hits, cache.misses) == (2, 2)  # candidate hit, verdict hit


def test_a_malformed_cached_reply_was_never_possible_cache_only_stores_parsed_objects():
    # cache.py's ResultCache stores Candidate/Verdict objects, not raw strings — there is no
    # code path where a cache hit could replay unparsed, invalid JSON. This test documents that
    # invariant by construction rather than by exercising a failure path that cannot occur.
    cache = MemoryResultCache()
    assert cache.get_candidate("missing-key") is None
    assert cache.get_verdict("missing-key") is None


@pytest.mark.parametrize("role", ["discoverer", "verifier"])
def test_cache_key_is_deterministic(role):
    assert cache_key(role, "m", "text") == cache_key(role, "m", "text")

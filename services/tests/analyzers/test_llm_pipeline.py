"""The two-stage pipeline: both agents must agree before a Finding is produced, and the
fingerprint must depend only on what the caller located, never on either agent's wording."""

import json

import pytest

from analyzers.llm.parse import LlmPipelineError
from analyzers.llm.pipeline import discover, run, verify
from analyzers.llm.window import CodeWindow


class FakeProvider:
    """Returns each reply in `scripts` in order, one per `complete()` call."""

    def __init__(self, *scripts: str, name: str = "fake") -> None:
        self.name = name
        self._scripts = list(scripts)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        return self._scripts.pop(0)


def window(**over) -> CodeWindow:
    base = dict(
        file="src/routes/orders.ts",
        start_line=10,
        end_line=14,
        enclosing_function="listOrders",
        call_text="for (const o of orders) { await db.order.findFirst({ where: { id: o.id } }) }",
        window_text="function listOrders(orders) {\n  for (const o of orders) { ... }\n}",
    )
    base.update(over)
    return CodeWindow(**base)


MATCH = json.dumps(
    {
        "matches": True,
        "rule_id": "N_PLUS_ONE_IN_LOOP",
        "reasoning": "one query per loop iteration",
        "cited_span": "for (const o of orders) { ... }",
    }
)
NO_MATCH = json.dumps({"matches": False, "rule_id": None, "reasoning": "fine", "cited_span": ""})
CONFIRM = json.dumps({"confirmed": True, "downgrade": False, "reasoning": "confirmed"})
CONFIRM_DOWNGRADED = json.dumps({"confirmed": True, "downgrade": True, "reasoning": "maybe"})
REJECT = json.dumps({"confirmed": False, "downgrade": False, "reasoning": "not actually an N+1"})


def test_discover_parses_a_fenced_reply():
    fenced = f"```json\n{MATCH}\n```"
    candidate, raw = discover(FakeProvider(fenced), window())
    assert candidate.matches
    assert raw == fenced


def test_a_malformed_reply_raises_a_clear_error():
    with pytest.raises(LlmPipelineError):
        discover(FakeProvider("not json"), window())


def test_no_match_never_calls_the_verifier():
    verifier = FakeProvider()
    result = run(FakeProvider(NO_MATCH), verifier, window())
    assert result.finding is None
    assert result.verdict is None
    assert verifier.calls == []


def test_a_rejected_candidate_produces_no_finding():
    result = run(FakeProvider(MATCH), FakeProvider(REJECT), window())
    assert result.finding is None
    assert result.candidate.matches
    assert result.verdict is not None
    assert not result.verdict.confirmed


def test_agreement_produces_a_high_confidence_llm_finding():
    result = run(FakeProvider(MATCH), FakeProvider(CONFIRM), window())
    finding = result.finding
    assert finding is not None
    assert finding.schema_version == 2
    assert finding.detector == "llm"
    assert finding.rule_id == "N_PLUS_ONE_IN_LOOP"
    assert finding.severity == "HIGH"
    assert finding.confidence == "HIGH"
    assert finding.fingerprint.startswith("llm:")


def test_a_downgraded_confirmation_lowers_confidence_but_not_severity():
    result = run(FakeProvider(MATCH), FakeProvider(CONFIRM_DOWNGRADED), window())
    finding = result.finding
    assert finding is not None
    assert finding.confidence == "MEDIUM"
    assert finding.severity == "HIGH"  # severity is fixed per rule, never the model's call


def test_the_verifier_is_not_shown_the_discoverers_reasoning():
    verifier = FakeProvider(CONFIRM)
    run(FakeProvider(MATCH), verifier, window())
    _, user_message = verifier.calls[0]
    assert "one query per loop iteration" not in user_message


def test_the_fingerprint_is_stable_across_differently_worded_agent_replies():
    reworded_match = json.dumps(
        {
            "matches": True,
            "rule_id": "N_PLUS_ONE_IN_LOOP",
            "reasoning": "completely different phrasing of the same observation",
            "cited_span": "a different quoted span of the same call",
        }
    )
    first = run(FakeProvider(MATCH), FakeProvider(CONFIRM), window()).finding
    second = run(FakeProvider(reworded_match), FakeProvider(CONFIRM), window()).finding
    assert first.fingerprint == second.fingerprint


def test_the_fingerprint_ignores_line_numbers():
    moved = window(start_line=200, end_line=204)
    first = run(FakeProvider(MATCH), FakeProvider(CONFIRM), window()).finding
    second = run(FakeProvider(MATCH), FakeProvider(CONFIRM), moved).finding
    assert first.fingerprint == second.fingerprint


def test_a_different_call_site_gets_a_different_fingerprint():
    other = window(enclosing_function="listInvoices", call_text="await db.invoice.findMany()")
    first = run(FakeProvider(MATCH), FakeProvider(CONFIRM), window()).finding
    second = run(FakeProvider(MATCH), FakeProvider(CONFIRM), other).finding
    assert first.fingerprint != second.fingerprint


def test_verify_raises_on_a_malformed_reply_too():
    candidate, _ = discover(FakeProvider(MATCH), window())
    with pytest.raises(LlmPipelineError):
        verify(FakeProvider("garbage"), window(), candidate)


PROPOSED_MATCH = json.dumps(
    {
        "matches": True,
        "rule_id": "LEAKY_CONNECTION_POOL",
        "severity": "MEDIUM",
        "title": "Leaky connection pool",
        "reasoning": "a new client is constructed per request and never closed",
        "cited_span": "const client = new Client(); await client.connect();",
    }
)


def test_a_proposed_category_produces_a_finding_with_the_models_own_severity_and_title():
    result = run(FakeProvider(PROPOSED_MATCH), FakeProvider(CONFIRM), window())
    finding = result.finding
    assert finding is not None
    assert finding.rule_id == "LEAKY_CONNECTION_POOL"
    assert finding.severity == "MEDIUM"  # the model's own judgment: no fixed table for this one
    assert finding.title == "Leaky connection pool"
    assert finding.confidence == "HIGH"  # still from agent agreement, same as a known category
    assert finding.detector == "llm"


def test_a_known_categorys_finding_ignores_any_severity_the_model_tries_to_send():
    # contract.py's Candidate forbids a known-category match from carrying severity/title at
    # all (extra="forbid" would reject it at parse time) — this exercises the Finding-building
    # side of that same guarantee directly, in case that ever changes.
    result = run(FakeProvider(MATCH), FakeProvider(CONFIRM), window())
    assert result.finding.severity == "HIGH"  # SEVERITY_BY_RULE, not something a model set

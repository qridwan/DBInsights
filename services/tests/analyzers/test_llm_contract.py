"""The structural guards in contract.py: what lets a reply become a Candidate or Verdict at all."""

import pytest
from pydantic import ValidationError

from analyzers.llm.contract import Candidate, Verdict


def test_a_non_match_needs_no_rule_id():
    candidate = Candidate(matches=False, reasoning="nothing here", cited_span="")
    assert candidate.rule_id is None


def test_a_match_must_name_its_rule():
    with pytest.raises(ValidationError, match="must name"):
        Candidate(matches=True, rule_id=None)


def test_a_match_with_its_rule_validates():
    candidate = Candidate(matches=True, rule_id="N_PLUS_ONE_IN_LOOP", cited_span="for (...) {}")
    assert candidate.rule_id == "N_PLUS_ONE_IN_LOOP"


def test_a_proposed_category_without_severity_or_title_is_rejected():
    # "SOMETHING_ELSE" is a syntactically fine proposed id, but a proposal needs its own
    # severity and title (no fixed table exists for it) — see the next two tests for the
    # version of this that actually validates.
    with pytest.raises(ValidationError, match="severity"):
        Candidate(matches=True, rule_id="SOMETHING_ELSE")


def test_a_proposed_category_must_supply_its_own_severity_and_title():
    with pytest.raises(ValidationError, match="severity"):
        Candidate(matches=True, rule_id="LEAKY_CONNECTION_POOL", title="Leaky pool")
    with pytest.raises(ValidationError, match="title"):
        Candidate(matches=True, rule_id="LEAKY_CONNECTION_POOL", severity="MEDIUM")


def test_a_proposed_category_with_severity_and_title_validates():
    candidate = Candidate(
        matches=True,
        rule_id="LEAKY_CONNECTION_POOL",
        severity="MEDIUM",
        title="Leaky connection pool",
        reasoning="a new connection is opened per request and never closed",
    )
    assert candidate.rule_id == "LEAKY_CONNECTION_POOL"
    assert candidate.severity == "MEDIUM"


def test_a_known_categorys_match_needs_no_severity_or_title():
    candidate = Candidate(matches=True, rule_id="MISSING_PAGINATION")
    assert candidate.severity is None
    assert candidate.title is None


def test_a_malformed_proposed_id_is_rejected():
    for bad in (
        "lowercase_id",
        "HAS SPACE",
        "_LEADING_UNDERSCORE",
        "TRAILING_",
        "123_STARTS_NUMERIC",
        "",
    ):
        with pytest.raises(ValidationError):
            Candidate(matches=True, rule_id=bad, severity="LOW", title="t")


def test_neither_contract_accepts_a_confidence_field():
    # Candidate does accept `severity` now (trusted only for a proposed, non-known category —
    # see test_a_proposed_category_must_supply_its_own_severity_and_title), but never confidence.
    with pytest.raises(ValidationError):
        Candidate(matches=False, confidence="HIGH")
    with pytest.raises(ValidationError):
        Verdict(confirmed=True, confidence="HIGH")
    with pytest.raises(ValidationError):
        Verdict(confirmed=True, severity="HIGH")


def test_a_verdict_defaults_to_no_downgrade():
    verdict = Verdict(confirmed=True)
    assert verdict.downgrade is False

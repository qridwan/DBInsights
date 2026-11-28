"""The two-stage pipeline (DESIGN.md): Discoverer proposes, Verifier independently confirms.

Only a window both agents agree on becomes a `Finding`. Confidence comes from that agreement,
never either agent's self-report — nothing in `contract.py` lets an agent state one directly.
"""

import hashlib
from dataclasses import dataclass

from analyzers.finding import Evidence, Finding

from .cache import ResultCache, cache_key
from .contract import KNOWN_RULE_IDS, SEVERITY_BY_RULE, Candidate, Verdict
from .parse import parse_candidate, parse_verdict
from .prompt import discoverer_system, discoverer_user, verifier_system, verifier_user
from .provider import Provider
from .window import CodeWindow


@dataclass(frozen=True)
class PipelineResult:
    """Everything one window's run produced, including both agents' raw replies.

    The raw text travels with the result, not just to a log, so a later audit — or the
    stability experiment (M9.4), which needs to compare runs — can replay exactly what each
    agent was shown and said.
    """

    finding: Finding | None
    candidate: Candidate
    verdict: Verdict | None
    discoverer_reply: str
    verifier_reply: str | None


def _fingerprint(rule_id: str, window: CodeWindow) -> str:
    """Derived only from structure the caller located, never from either agent's wording.

    Matches `CLAUDE.md`'s fingerprint rule for the deterministic rules: stable when unrelated
    lines shift, never derived from line numbers. `window.call_text` is whitespace-normalized
    so reformatting alone does not change the fingerprint, the same reason the normalization
    exists in `analyzers/sql/fingerprint.py`.
    """
    normalized_call = " ".join(window.call_text.split())
    digest = hashlib.sha256(
        "|".join([rule_id, window.file, window.enclosing_function, normalized_call]).encode("utf-8")
    ).hexdigest()[:16]
    return f"llm:{digest}"


def discover(provider: Provider, window: CodeWindow) -> tuple[Candidate, str]:
    reply = provider.complete(discoverer_system(), discoverer_user(window))
    return parse_candidate(reply), reply


def verify(provider: Provider, window: CodeWindow, candidate: Candidate) -> tuple[Verdict, str]:
    reply = provider.complete(verifier_system(), verifier_user(window, candidate))
    return parse_verdict(reply), reply


def _finding(candidate: Candidate, verdict: Verdict, window: CodeWindow) -> Finding:
    rule_id = candidate.rule_id
    assert rule_id is not None  # Candidate's own validator guarantees this when matches is True
    known = rule_id in KNOWN_RULE_IDS
    # Severity is fixed per rule for the 5 known categories (never the model's call); a proposed
    # category has no table to fall back to, so the model's own judgment is used instead —
    # Candidate's validator already guarantees severity is present whenever rule_id is not known.
    severity = SEVERITY_BY_RULE[rule_id] if known else candidate.severity
    assert severity is not None
    title = f"{rule_id.replace('_', ' ').title()} (LLM-detected)" if known else candidate.title
    assert title
    return Finding(
        schema_version=2,
        rule_id=rule_id,
        severity=severity,
        confidence="MEDIUM" if verdict.downgrade else "HIGH",
        file=window.file,
        line=window.start_line,
        end_line=window.end_line,
        title=title,
        body=candidate.reasoning,
        evidence=[
            Evidence(
                source="STATIC_SOURCE",
                description=candidate.cited_span or window.call_text,
                file=window.file,
                line=window.start_line,
            )
        ],
        fingerprint=_fingerprint(rule_id, window),
        detector="llm",
    )


def run(discoverer: Provider, verifier: Provider, window: CodeWindow) -> PipelineResult:
    """Runs one window through both agents. `.finding` is set only if both agents agree."""
    candidate, discoverer_reply = discover(discoverer, window)
    if not candidate.matches:
        return PipelineResult(None, candidate, None, discoverer_reply, None)

    verdict, verifier_reply = verify(verifier, window, candidate)
    if not verdict.confirmed:
        return PipelineResult(None, candidate, verdict, discoverer_reply, verifier_reply)

    finding = _finding(candidate, verdict, window)
    return PipelineResult(finding, candidate, verdict, discoverer_reply, verifier_reply)


def run_cached(
    discoverer: Provider, verifier: Provider, window: CodeWindow, cache: ResultCache
) -> PipelineResult:
    """Same as `run`, but checks `cache` before calling either agent and fills it in afterward.

    The cache key is (prompt version, model, role, window content) — not the scan or the
    project — so the single biggest cost lever applies automatically: re-running an AI scan on
    a project where most files are unchanged costs almost nothing, because almost every window's
    key is identical to one already answered. A cache hit never calls `provider.complete()`, so
    it costs no tokens and cannot move `provider.usage`.
    """
    # Keyed on the exact message each role is sent (prompt.py), not a hand-picked subset of
    # CodeWindow's fields — correct by construction even if prompt.py starts including more of
    # the window later, since whatever changes there changes this key too, automatically.
    d_key = cache_key("discoverer", discoverer.name, discoverer_user(window))
    candidate = cache.get_candidate(d_key)
    discoverer_reply = "(cache hit)"
    if candidate is None:
        candidate, discoverer_reply = discover(discoverer, window)
        cache.put_candidate(d_key, candidate)
    if not candidate.matches:
        return PipelineResult(None, candidate, None, discoverer_reply, None)

    # candidate.cited_span/.reasoning are deliberately excluded from this key's inputs — the
    # Verifier is never shown them (DESIGN.md) — but verifier_user() embeds candidate.rule_id,
    # so keying on its actual output already carries exactly that dependency, nothing more.
    v_key = cache_key("verifier", verifier.name, verifier_user(window, candidate))
    verdict = cache.get_verdict(v_key)
    verifier_reply = "(cache hit)"
    if verdict is None:
        verdict, verifier_reply = verify(verifier, window, candidate)
        cache.put_verdict(v_key, verdict)
    if not verdict.confirmed:
        return PipelineResult(None, candidate, verdict, discoverer_reply, verifier_reply)

    finding = _finding(candidate, verdict, window)
    return PipelineResult(finding, candidate, verdict, discoverer_reply, verifier_reply)

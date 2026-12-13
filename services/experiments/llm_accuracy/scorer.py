"""Runs Approach D's full two-stage pipeline over each fixture case and scores it against the
convention `manifest.py` reads: a `positive.*` file must produce a confirmed Finding for the
case's rule; a `near-miss.*` file must not.

Two reports, never merged (DESIGN.md): `group == "prisma"` is comparable to `packages/core`'s own
rules (a real accuracy comparison); every other group is Approach D generalizing to an ORM or raw
SQL shape core cannot parse at all — reported as generalization evidence, not an accuracy delta
against approaches that structurally cannot attempt it.
"""

from dataclasses import dataclass
from pathlib import Path

from analyzers.llm.callsites import find_call_sites
from analyzers.llm.parse import LlmPipelineError
from analyzers.llm.pipeline import run
from analyzers.llm.provider import Provider

from .manifest import FixtureCase


@dataclass(frozen=True)
class CaseOutcome:
    case: FixtureCase
    #: Whether a confirmed Finding for `case.rule_id` appeared anywhere in positive.*.
    positive_detected: bool
    #: Whether one appeared in near-miss.* — True here is a false alarm. False when the case has
    #: no near-miss file at all (missing-index's cross-ORM cases; see fixtures/llm/README.md).
    near_miss_detected: bool


def _rule_detected(
    discoverer: Provider,
    verifier: Provider,
    directory: Path,
    filename_stem: str,
    rule_id: str,
    schema_text: str,
) -> bool:
    windows = [
        w
        for w in find_call_sites(directory, schema_text=schema_text)
        if Path(w.file).stem == filename_stem
    ]
    for window in windows:
        try:
            result = run(discoverer, verifier, window)
        except LlmPipelineError:
            # A reply outside the contract produces no finding; same as the benchmark runner.
            continue
        if result.finding is not None and result.finding.rule_id == rule_id:
            return True
    return False


def score_case(discoverer: Provider, verifier: Provider, case: FixtureCase) -> CaseOutcome:
    positive = _rule_detected(
        discoverer, verifier, case.directory, "positive", case.rule_id, case.schema_text
    )
    near_miss = (
        _rule_detected(
            discoverer, verifier, case.directory, "near-miss", case.rule_id, case.schema_text
        )
        if case.has_near_miss
        else False
    )
    return CaseOutcome(case, positive, near_miss)


def score_all(
    discoverer: Provider, verifier: Provider, cases: list[FixtureCase]
) -> list[CaseOutcome]:
    return [score_case(discoverer, verifier, case) for case in cases]


@dataclass(frozen=True)
class GroupScore:
    group: str
    true_positives: int
    false_negatives: int
    #: False alarms raised on the group's near-miss files specifically.
    near_miss_false_alarms: int
    near_miss_total: int

    @property
    def recall(self) -> float | None:
        """Of the known-positive cases, how many were confirmed. A real recall number: every
        case has exactly one known-positive example, by fixture construction."""
        denom = self.true_positives + self.false_negatives
        return self.true_positives / denom if denom else None

    @property
    def near_miss_false_alarm_rate(self) -> float | None:
        """Deliberately not called "precision": `fixtures/llm`'s near-misses are a handful of
        hand-picked traps designed to look similar to their positive, not a representative
        sample of true negatives — this is a proxy for one specific failure mode, not a general
        false-positive rate."""
        return self.near_miss_false_alarms / self.near_miss_total if self.near_miss_total else None


def score_group(outcomes: list[CaseOutcome], group: str) -> GroupScore:
    in_group = [o for o in outcomes if o.case.group == group]
    near_miss_cases = [o for o in in_group if o.case.has_near_miss]
    return GroupScore(
        group=group,
        true_positives=sum(1 for o in in_group if o.positive_detected),
        false_negatives=sum(1 for o in in_group if not o.positive_detected),
        near_miss_false_alarms=sum(1 for o in near_miss_cases if o.near_miss_detected),
        near_miss_total=len(near_miss_cases),
    )


def score_by_group(outcomes: list[CaseOutcome]) -> dict[str, GroupScore]:
    groups = dict.fromkeys(o.case.group for o in outcomes)
    return {group: score_group(outcomes, group) for group in groups}

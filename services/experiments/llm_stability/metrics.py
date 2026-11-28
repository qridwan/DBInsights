"""Whether the pipeline's confirm/reject decision on a window is the same across repeated runs.

DESIGN.md (`services/analyzers/llm/DESIGN.md`): a `Finding`'s fingerprint is derived only from
structure the caller located, never from either agent's wording — so two confirmations of the
*same* window should always carry the *same* fingerprint by construction. What can still vary
between runs, even at temperature 0, is whether the agents confirm the window at all. This
module measures exactly that, and is the gate M9.0 set before any accuracy number from this
approach (M9.5) is trusted.
"""

from dataclasses import dataclass

from analyzers.llm.pipeline import PipelineResult, run
from analyzers.llm.provider import Provider
from analyzers.llm.window import CodeWindow


@dataclass(frozen=True)
class WindowStability:
    window: CodeWindow
    #: How many of `repetitions` runs produced a Finding for this window.
    confirmations: int
    repetitions: int
    #: Distinct fingerprints seen among the runs that did produce a Finding.
    fingerprints: frozenset[str]

    @property
    def unanimous(self) -> bool:
        """Every repetition reached the same confirm/reject decision."""
        return self.confirmations in (0, self.repetitions)

    @property
    def fingerprint_consistent(self) -> bool:
        """A regression here means something non-structural leaked into the fingerprint."""
        return len(self.fingerprints) <= 1


@dataclass(frozen=True)
class StabilityReport:
    per_window: tuple[WindowStability, ...]
    repetitions: int

    @property
    def unanimous_rate(self) -> float:
        if not self.per_window:
            return 1.0
        return sum(1 for w in self.per_window if w.unanimous) / len(self.per_window)

    @property
    def fingerprint_consistency_rate(self) -> float:
        confirmed = [w for w in self.per_window if w.confirmations > 0]
        if not confirmed:
            return 1.0
        return sum(1 for w in confirmed if w.fingerprint_consistent) / len(confirmed)


def measure_stability(
    discoverer: Provider, verifier: Provider, windows: list[CodeWindow], repetitions: int
) -> StabilityReport:
    """Runs every window `repetitions` times and reports how often the decision agreed.

    Iterates repetitions outer, windows inner, so a `Provider` whose replies are read off a
    fixed, ordered script (as tests use) stays easy to reason about and to debug.
    """
    confirmations = [0] * len(windows)
    fingerprints: list[set[str]] = [set() for _ in windows]
    for _ in range(repetitions):
        for i, window in enumerate(windows):
            result: PipelineResult = run(discoverer, verifier, window)
            if result.finding is not None:
                confirmations[i] += 1
                fingerprints[i].add(result.finding.fingerprint)
    per_window = tuple(
        WindowStability(windows[i], confirmations[i], repetitions, frozenset(fingerprints[i]))
        for i in range(len(windows))
    )
    return StabilityReport(per_window, repetitions)

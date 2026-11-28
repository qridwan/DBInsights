"""The stability metric (M9.4): does it correctly tell a perfectly consistent detector from a
flaky one, and does it never see fingerprint inconsistency where there is none (by construction,
per DESIGN.md)."""

import json

from analyzers.llm.window import CodeWindow
from experiments.llm_stability.metrics import measure_stability


class ScriptedProvider:
    """Decides its reply from the prompt text and a running call count, so a test can script
    exactly how an answer changes across repeated runs (to simulate flakiness) or doesn't (to
    simulate a stable detector). `reply_for(user_message, call_number)` -> reply text."""

    def __init__(self, reply_for) -> None:
        self.name = "fake"
        self._reply_for = reply_for
        self._calls = 0

    def complete(self, system: str, user: str) -> str:
        self._calls += 1
        return self._reply_for(user, self._calls)


def window(name: str = "listOrders") -> CodeWindow:
    return CodeWindow(
        file="src/orders.ts",
        start_line=1,
        end_line=1,
        enclosing_function=name,
        call_text="await db.order.findMany()",
        window_text="await db.order.findMany()",
    )


MATCH = json.dumps(
    {"matches": True, "rule_id": "MISSING_PAGINATION", "reasoning": "r", "cited_span": "c"}
)
NO_MATCH = json.dumps({"matches": False, "rule_id": None, "reasoning": "r", "cited_span": ""})
CONFIRM = json.dumps({"confirmed": True, "downgrade": False, "reasoning": "r"})
REJECT = json.dumps({"confirmed": False, "downgrade": False, "reasoning": "r"})


def test_a_perfectly_consistent_detector_scores_full_marks():
    discoverer = ScriptedProvider(lambda user, n: MATCH)
    verifier = ScriptedProvider(lambda user, n: CONFIRM)
    report = measure_stability(discoverer, verifier, [window()], repetitions=5)
    assert report.unanimous_rate == 1.0
    assert report.fingerprint_consistency_rate == 1.0
    assert report.per_window[0].confirmations == 5


def test_a_detector_that_flips_its_answer_is_not_unanimous():
    # Matches on odd calls, declines on even ones: flips every repetition.
    discoverer = ScriptedProvider(lambda user, n: MATCH if n % 2 else NO_MATCH)
    verifier = ScriptedProvider(lambda user, n: CONFIRM)
    report = measure_stability(discoverer, verifier, [window()], repetitions=4)
    assert report.per_window[0].confirmations == 2
    assert report.unanimous_rate == 0.0


def test_a_consistently_rejecting_detector_is_still_unanimous():
    discoverer = ScriptedProvider(lambda user, n: MATCH)
    verifier = ScriptedProvider(lambda user, n: REJECT)
    report = measure_stability(discoverer, verifier, [window()], repetitions=3)
    assert report.per_window[0].confirmations == 0
    assert report.unanimous_rate == 1.0  # unanimous about rejecting, every time


def test_fingerprint_consistency_holds_even_when_the_models_wording_varies():
    def discover_reply(user: str, n: int) -> str:
        return json.dumps(
            {
                "matches": True,
                "rule_id": "MISSING_PAGINATION",
                "reasoning": f"worded differently on call {n}",
                "cited_span": f"a different quote {n}",
            }
        )

    discoverer = ScriptedProvider(discover_reply)
    verifier = ScriptedProvider(lambda user, n: CONFIRM)
    report = measure_stability(discoverer, verifier, [window()], repetitions=5)
    assert report.fingerprint_consistency_rate == 1.0
    assert len(report.per_window[0].fingerprints) == 1


def test_an_empty_window_list_reports_perfect_stability_vacuously():
    report = measure_stability(
        ScriptedProvider(lambda user, n: ""),
        ScriptedProvider(lambda user, n: ""),
        [],
        repetitions=5,
    )
    assert report.unanimous_rate == 1.0
    assert report.fingerprint_consistency_rate == 1.0


def test_stability_is_tracked_independently_per_window():
    stable, flaky = window("stableFn"), window("flakyFn")
    flaky_calls = {"n": 0}

    def discover_reply(user: str, n: int) -> str:
        if "flakyFn" in user:
            flaky_calls["n"] += 1
            return MATCH if flaky_calls["n"] % 2 else NO_MATCH
        return MATCH

    discoverer = ScriptedProvider(discover_reply)
    verifier = ScriptedProvider(lambda user, n: CONFIRM)
    report = measure_stability(discoverer, verifier, [stable, flaky], repetitions=4)
    by_function = {w.window.enclosing_function: w for w in report.per_window}
    assert by_function["stableFn"].unanimous
    assert not by_function["flakyFn"].unanimous

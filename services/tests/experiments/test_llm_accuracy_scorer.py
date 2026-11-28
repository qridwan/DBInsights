"""The scoring math (M9.5): true positives/false negatives from positive.* files, false alarms
from near-miss.* files, kept separate per group (DESIGN.md: prisma vs. cross-ORM, never blended)."""

import json
from pathlib import Path

from experiments.llm_accuracy.manifest import FixtureCase
from experiments.llm_accuracy.scorer import score_all, score_by_group, score_case

MATCH_N_PLUS_ONE = json.dumps(
    {"matches": True, "rule_id": "N_PLUS_ONE_IN_LOOP", "reasoning": "r", "cited_span": "c"}
)
NO_MATCH = json.dumps({"matches": False, "rule_id": None, "reasoning": "r", "cited_span": ""})
CONFIRM = json.dumps({"confirmed": True, "downgrade": False, "reasoning": "r"})
REJECT = json.dumps({"confirmed": False, "downgrade": False, "reasoning": "r"})


class ScriptedProvider:
    def __init__(self, reply_for) -> None:
        self.name = "fake"
        self._reply_for = reply_for

    def complete(self, system: str, user: str) -> str:
        return self._reply_for(user)


def case(tmp_path: Path, group: str, has_near_miss: bool = True) -> FixtureCase:
    d = tmp_path / group
    d.mkdir(parents=True, exist_ok=True)
    (d / "positive.ts").write_text(
        "async function f(items) {\n"
        "  for (const it of items) {\n"
        "    await db.thing.findFirst({ where: { id: it.id } });\n"
        "  }\n"
        "}\n"
    )
    if has_near_miss:
        # Still loop-shaped, so discovery still produces a window to ask the scripted provider
        # about — a real near-miss has no loop at all and produces no window, which is a
        # different, already-covered case (test_a_case_with_no_near_miss_file_...).  This one
        # exists to drive the scorer's bookkeeping when a (scripted) model answer says yes.
        (d / "near-miss.ts").write_text(
            "async function g(ids) {\n"
            "  const batch = db.thing.findMany({ where: { id: { in: ids } }, take: ids.length });\n"
            "  for (const id of ids) {\n"
            "    await db.thing.findFirst({ where: { id, batchId: batch.id } });\n"
            "  }\n"
            "}\n"
        )
    return FixtureCase(
        group=group,
        rule_id="N_PLUS_ONE_IN_LOOP",
        directory=d,
        schema_text="",
        has_near_miss=has_near_miss,
    )


def test_a_confirmed_positive_and_a_clean_near_miss_score_perfectly(tmp_path):
    c = case(tmp_path, "prisma")
    # "batchId" only appears in the near-miss window text — a stand-in for a well-behaved model
    # correctly declining it even though, structurally, discovery still surfaced a window.
    discoverer = ScriptedProvider(lambda user: NO_MATCH if "batchId" in user else MATCH_N_PLUS_ONE)
    verifier = ScriptedProvider(lambda user: CONFIRM)
    outcome = score_case(discoverer, verifier, c)
    assert outcome.positive_detected
    assert not outcome.near_miss_detected


def test_a_missed_positive_is_a_false_negative(tmp_path):
    c = case(tmp_path, "prisma")
    discoverer = ScriptedProvider(lambda user: NO_MATCH)
    verifier = ScriptedProvider(lambda user: CONFIRM)
    outcome = score_case(discoverer, verifier, c)
    assert not outcome.positive_detected

    group = score_by_group([outcome])["prisma"]
    assert group.true_positives == 0
    assert group.false_negatives == 1
    assert group.recall == 0.0


def test_a_rejected_discoverer_candidate_is_also_a_false_negative(tmp_path):
    c = case(tmp_path, "prisma")
    discoverer = ScriptedProvider(lambda user: MATCH_N_PLUS_ONE)
    verifier = ScriptedProvider(lambda user: REJECT)
    outcome = score_case(discoverer, verifier, c)
    assert not outcome.positive_detected


def test_a_false_alarm_on_the_near_miss_file_is_counted_separately_from_recall(tmp_path):
    c = case(tmp_path, "prisma")
    # Matches (and confirms) everything, including the near-miss.
    discoverer = ScriptedProvider(lambda user: MATCH_N_PLUS_ONE)
    verifier = ScriptedProvider(lambda user: CONFIRM)
    outcome = score_case(discoverer, verifier, c)
    assert outcome.positive_detected
    assert outcome.near_miss_detected

    group = score_by_group([outcome])["prisma"]
    assert group.recall == 1.0  # the positive was still correctly found
    assert group.near_miss_false_alarms == 1
    assert group.near_miss_total == 1
    assert group.near_miss_false_alarm_rate == 1.0


def test_a_case_with_no_near_miss_file_contributes_nothing_to_the_false_alarm_rate(tmp_path):
    c = case(tmp_path, "cross-orm-x", has_near_miss=False)
    discoverer = ScriptedProvider(lambda user: MATCH_N_PLUS_ONE)
    verifier = ScriptedProvider(lambda user: CONFIRM)
    outcome = score_case(discoverer, verifier, c)
    assert not outcome.near_miss_detected  # nothing to detect; trivially False

    group = score_by_group([outcome])["cross-orm-x"]
    assert group.near_miss_total == 0
    assert group.near_miss_false_alarm_rate is None


def test_groups_are_scored_independently_and_never_blended(tmp_path):
    prisma_case = case(tmp_path, "prisma")
    orm_case = case(tmp_path / "orm", "drizzle")
    discoverer = ScriptedProvider(lambda user: MATCH_N_PLUS_ONE if "for (" in user else NO_MATCH)
    verifier = ScriptedProvider(lambda user: CONFIRM)

    outcomes = score_all(discoverer, verifier, [prisma_case, orm_case])
    groups = score_by_group(outcomes)

    assert set(groups) == {"prisma", "drizzle"}
    assert groups["prisma"].recall == 1.0
    assert groups["drizzle"].recall == 1.0
    assert groups["prisma"] is not groups["drizzle"]

"""Manifest discovery (M9.5) against the real fixture trees: a sanity check that the convention
`fixtures/source/rules/*` and `fixtures/llm/*` both follow is actually read correctly, independent
of any provider."""

from pathlib import Path

from experiments.llm_accuracy.manifest import RULE_DIR_TO_ID, discover_cases

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURES_LLM = REPO_ROOT / "fixtures" / "llm"
FIXTURES_SOURCE_RULES = REPO_ROOT / "fixtures" / "source" / "rules"


def test_every_prisma_rule_directory_is_discovered():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    prisma_rules = {c.rule_id for c in cases if c.group == "prisma"}
    assert prisma_rules == set(RULE_DIR_TO_ID.values())


def test_every_cross_orm_client_is_discovered():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    groups = {c.group for c in cases}
    assert {"drizzle", "typeorm", "raw-pg", "supabase", "raw-sql"} <= groups


def test_missing_index_cases_carry_their_schema_text():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    index_cases = [c for c in cases if c.rule_id == "MISSING_INDEX_ON_FILTERED_FIELD"]
    assert index_cases
    for case in index_cases:
        assert case.schema_text, (case.group, case.directory)


def test_the_prisma_missing_index_case_uses_the_shared_schema_core_itself_tests_against():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    prisma_index = next(
        c for c in cases if c.group == "prisma" and c.rule_id == "MISSING_INDEX_ON_FILTERED_FIELD"
    )
    assert "Invoice" in prisma_index.schema_text
    assert "amountCents" in prisma_index.schema_text


def test_cross_orm_missing_index_cases_have_no_near_miss_by_design():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    for case in cases:
        if case.rule_id == "MISSING_INDEX_ON_FILTERED_FIELD" and case.group != "prisma":
            assert not case.has_near_miss


def test_raw_sql_only_covers_unbounded_mutation():
    cases = discover_cases(FIXTURES_LLM, FIXTURES_SOURCE_RULES)
    raw_sql_rules = {c.rule_id for c in cases if c.group == "raw-sql"}
    assert raw_sql_rules == {"UNBOUNDED_MUTATION"}


def test_omitting_the_prisma_fixtures_gives_a_d_only_manifest():
    cases = discover_cases(FIXTURES_LLM)
    assert all(c.group != "prisma" for c in cases)
    assert cases  # the cross-ORM groups are still there

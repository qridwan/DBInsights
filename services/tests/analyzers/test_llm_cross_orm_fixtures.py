"""Cross-ORM fixtures (M9.3, `fixtures/llm/`): the same discovery heuristic (M9.2) exercised
against Drizzle, TypeORM, raw node-postgres, and Supabase's JS client, plus plain `.sql` files.

Assertions are scoped to the specific category each fixture is about, not "zero windows" for a
near-miss — see `fixtures/llm/README.md` for why (a near-miss for one category can still,
correctly, surface a different one).
"""

from pathlib import Path

import pytest

from analyzers.llm.callsites import find_call_sites

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "llm"
ORMS = ["drizzle", "typeorm", "raw-pg", "supabase"]


def windows_for(*parts: str):
    return find_call_sites(FIXTURES.joinpath(*parts))


def single_line_windows(orm: str, rule: str, filename: str) -> list:
    """Windows whose span is exactly one line — the shape only the in-loop (N+1) branch adds."""
    return [w for w in windows_for(orm, rule) if w.file == filename and w.start_line == w.end_line]


@pytest.mark.parametrize("orm", ORMS)
def test_n_plus_one_fires_only_inside_the_loop(orm):
    assert single_line_windows(orm, "n-plus-one", "positive.ts")
    assert not single_line_windows(orm, "n-plus-one", "near-miss.ts")


@pytest.mark.parametrize("orm", ORMS)
def test_missing_pagination_fires_only_without_a_bound(orm):
    positive = [w for w in windows_for(orm, "missing-pagination") if w.file == "positive.ts"]
    near_miss = [w for w in windows_for(orm, "missing-pagination") if w.file == "near-miss.ts"]
    assert positive
    assert not near_miss


@pytest.mark.parametrize("orm", ORMS)
def test_unbounded_mutation_fires_only_without_a_restriction(orm):
    positive = [w for w in windows_for(orm, "unbounded-mutation") if w.file == "positive.ts"]
    near_miss = [w for w in windows_for(orm, "unbounded-mutation") if w.file == "near-miss.ts"]
    assert positive
    assert not near_miss


def _paired_windows(orm: str, filename: str) -> list:
    """Windows spanning two lines — the shape only the sequential-awaits pairing adds."""
    return [
        w
        for w in windows_for(orm, "sequential-awaits")
        if w.file == filename and w.end_line > w.start_line and "\n" in w.call_text
    ]


@pytest.mark.parametrize("orm", ORMS)
def test_sequential_awaits_pairs_only_without_promise_all(orm):
    assert _paired_windows(orm, "positive.ts")
    assert not _paired_windows(orm, "near-miss.ts")


@pytest.mark.parametrize("orm", ORMS)
def test_missing_index_candidates_carry_a_schema_excerpt(orm):
    schema_text = FIXTURES.joinpath(orm, "missing-index", "schema.sql").read_text()
    windows = find_call_sites(FIXTURES / orm / "missing-index", schema_text=schema_text)
    assert any(
        "schema context" in w.window_text and "orders" in w.window_text.lower() for w in windows
    )


def test_raw_sql_files_need_no_orm_at_all():
    windows = windows_for("raw-sql", "unbounded-mutation")
    flagged = {w.file for w in windows}
    assert "positive.sql" in flagged
    assert "near-miss.sql" not in flagged

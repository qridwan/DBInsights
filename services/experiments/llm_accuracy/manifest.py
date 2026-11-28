"""Discovers scoring cases from the fixture conventions already used project-wide: a
`positive.*` file is expected to produce a confirmed Finding for its rule; a `near-miss.*` file
is expected not to. The same convention `fixtures/source/rules/*` (Prisma, consumed by
`packages/core`'s own tests) and `fixtures/llm/*` (cross-ORM, M9.3) both already follow.
"""

from dataclasses import dataclass
from pathlib import Path

from analyzers.llm.contract import RuleId

#: Rule-directory slug -> the RuleId it stands for. Both fixture trees use the same slugs.
RULE_DIR_TO_ID: dict[str, RuleId] = {
    "n-plus-one": "N_PLUS_ONE_IN_LOOP",
    "missing-index": "MISSING_INDEX_ON_FILTERED_FIELD",
    "missing-pagination": "MISSING_PAGINATION",
    "sequential-awaits": "SEQUENTIAL_INDEPENDENT_AWAITS",
    "unbounded-mutation": "UNBOUNDED_MUTATION",
}

#: fixtures/llm subdirectory that is `.sql`-only and has no per-ORM subfolder layout.
RAW_SQL_DIR = "raw-sql"

#: The Prisma fixtures' missing-index case has no schema file of its own (unlike fixtures/llm's
#: per-ORM schema.sql): packages/core's own test (packages/core/test/rules/rules.test.ts) points
#: every rule at this one shared schema, and missing-index is the only rule that cares which
#: fields it indexes (User/Project/Task are indexed; Invoice.amountCents and Invoice.teamId are
#: not, which is exactly what fixtures/source/rules/missing-index/positive.ts filters on).
PRISMA_SHARED_SCHEMA = Path("fixtures") / "source" / "schema.prisma"


@dataclass(frozen=True)
class FixtureCase:
    #: "prisma" (fixtures/source/rules, comparable to packages/core's own rules) or an ORM name
    #: ("drizzle", "typeorm", "raw-pg", "supabase", "raw-sql") — Approach D only; DESIGN.md: the
    #: two groups are never blended into one accuracy number.
    group: str
    rule_id: RuleId
    #: Directory containing exactly one positive.* file and, usually, one near-miss.* file.
    directory: Path
    #: Attached as schema context (missing-index only); "" for every other rule.
    schema_text: str
    has_near_miss: bool


def _case(
    group: str, rule_id: RuleId, directory: Path, schema_path: Path | None = None
) -> FixtureCase:
    schema = schema_path if schema_path is not None else directory / "schema.sql"
    return FixtureCase(
        group=group,
        rule_id=rule_id,
        directory=directory,
        schema_text=schema.read_text(encoding="utf-8") if schema.is_file() else "",
        has_near_miss=any(directory.glob("near-miss.*")),
    )


def discover_cases(
    fixtures_llm: Path, fixtures_source_rules: Path | None = None, repo_root: Path | None = None
) -> list[FixtureCase]:
    """`fixtures_source_rules` is optional: the Prisma comparison group needs it, the cross-ORM
    groups don't — a caller that only wants the D-only generalization table can omit it.
    `repo_root` locates `PRISMA_SHARED_SCHEMA`; defaults to two levels above `fixtures_source_rules`
    (…/fixtures/source/rules -> repo root) when it is given."""
    cases: list[FixtureCase] = []

    if fixtures_source_rules is not None:
        root = repo_root if repo_root is not None else fixtures_source_rules.parents[2]
        shared_schema = root / PRISMA_SHARED_SCHEMA
        for rule_dir, rule_id in RULE_DIR_TO_ID.items():
            directory = fixtures_source_rules / rule_dir
            if directory.is_dir():
                schema_path = (
                    shared_schema if rule_id == "MISSING_INDEX_ON_FILTERED_FIELD" else None
                )
                cases.append(_case("prisma", rule_id, directory, schema_path))

    if fixtures_llm.is_dir():
        for orm_dir in sorted(
            p for p in fixtures_llm.iterdir() if p.is_dir() and p.name != RAW_SQL_DIR
        ):
            for rule_dir, rule_id in RULE_DIR_TO_ID.items():
                directory = orm_dir / rule_dir
                if directory.is_dir():
                    cases.append(_case(orm_dir.name, rule_id, directory))

        raw_sql = fixtures_llm / RAW_SQL_DIR / "unbounded-mutation"
        if raw_sql.is_dir():
            cases.append(_case(RAW_SQL_DIR, "UNBOUNDED_MUTATION", raw_sql))

    return cases

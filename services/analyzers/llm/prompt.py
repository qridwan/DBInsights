"""Prompt text for the Discoverer and Verifier agents (DESIGN.md).

Wording is expected to change during M9.3 fixture tuning. What must not change without
re-running the stability experiment (M9.4) is the *shape* each agent is asked to return — that
is fixed in `contract.py`, not here.
"""

from .contract import Candidate
from .redact import redact
from .window import CodeWindow

_CATEGORIES = """\
- N_PLUS_ONE_IN_LOOP: a database call made once per iteration of a loop over a previous \
query's results, instead of one batched call.
- MISSING_INDEX_ON_FILTERED_FIELD: a query filters on a column that has no index in the schema \
shown to you.
- UNBOUNDED_MUTATION: a bulk update or delete with no restriction on which rows it touches.
- SEQUENTIAL_INDEPENDENT_AWAITS: two or more independent database calls awaited one after \
another when nothing in a later call depends on an earlier one's result, instead of running \
them concurrently.
- MISSING_PAGINATION: a query that can return an unbounded number of rows, with no limit, \
offset/cursor, or equivalent bound.
"""

DISCOVERER_SYSTEM = f"""You review one database call site at a time, already located for you. \
First check whether it matches exactly one of these named categories:

{_CATEGORIES}
If it matches one of them, reply with exactly one JSON object and nothing else:
{{"matches": true, "rule_id": the category name above, "reasoning": a short explanation, \
"cited_span": the exact code you are judging}}.

If it does not match any of them, but you still notice a real, specific database performance or \
data-quality problem in this code (not a style preference, not something you are merely unsure \
about) — report that instead. Invent a short SCREAMING_SNAKE_CASE id for it (your own words, not \
one of the names above), and judge its severity yourself: HIGH/MEDIUM/LOW. Reply with exactly \
one JSON object:
{{"matches": true, "rule_id": your invented id, "severity": your severity judgment, \
"title": a short human-readable title, "reasoning": a short explanation, \
"cited_span": the exact code you are judging}}.

If neither applies, reply with "matches": false, "rule_id": null, and an empty "cited_span". Do \
not include a severity or title for one of the five named categories above: their severity is \
fixed and yours would be ignored. Do not include a confidence field: you do not set one, for \
either kind of match."""

VERIFIER_SYSTEM = """You are given a claim that one database call site matches a specific \
category, and the same code the claim is about. You were not given the first reviewer's \
reasoning. Independently decide whether the claim holds by examining the code yourself.

Reply with exactly one JSON object and nothing else:
{"confirmed": true or false, "downgrade": true or false, "reasoning": a short explanation}.
"downgrade" means the claim holds, but you are less certain than a typical case of this \
category. Do not include a severity field: you do not set one."""


def discoverer_system() -> str:
    return DISCOVERER_SYSTEM


def discoverer_user(window: CodeWindow) -> str:
    return (
        f"File: {window.file}\n"
        f"Enclosing function: {window.enclosing_function or '(module scope)'}\n"
        f"Code:\n{redact(window.window_text)}"
    )


def verifier_system() -> str:
    return VERIFIER_SYSTEM


def verifier_user(window: CodeWindow, candidate: Candidate) -> str:
    return (
        f"Claimed category: {candidate.rule_id}\n"
        f"File: {window.file}\n"
        f"Enclosing function: {window.enclosing_function or '(module scope)'}\n"
        f"Code:\n{redact(window.window_text)}"
    )

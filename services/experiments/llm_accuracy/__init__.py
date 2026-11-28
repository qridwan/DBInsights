"""The accuracy comparison (M9.5): Approach D scored against the fixture conventions, split into
the Prisma-comparable group and the cross-ORM, D-only groups (DESIGN.md — never blended).
"""

from .manifest import FixtureCase, discover_cases
from .scorer import CaseOutcome, GroupScore, score_all, score_by_group, score_case, score_group

__all__ = [
    "CaseOutcome",
    "FixtureCase",
    "GroupScore",
    "discover_cases",
    "score_all",
    "score_by_group",
    "score_case",
    "score_group",
]

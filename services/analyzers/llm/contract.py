"""What each agent in Approach D's two-stage pipeline may return, and nothing else.

`extra="forbid"` is the same structural guard the explanation layer uses (`api/explain/contract.
py`): a reply carrying a field outside the shape below does not validate, so it can never reach
a `Finding`. Confidence is always derived from whether the two agents agree (`pipeline.run`),
never from either agent's own self-rating — nothing here lets an agent state one directly.

Severity is a narrower story, split in two by `KNOWN_RULE_IDS` (RQ7's original, generalized
scope): for one of the 5 known categories, severity is still fixed by `SEVERITY_BY_RULE` — the
same table `packages/core`'s rules use — and the model has no field to override it, keeping that
comparison meaningful. For anything else — a category the Discoverer proposes on its own,
something the fixed 5 don't name — there is no table to fix it from, so the model supplies one
instead. That is a deliberate rigor trade-off, not an oversight: open-ended findings are useful
output, but they are not what M9.5's accuracy comparison scores, and `detector="llm"` plus the
dashboard's "AI-detected" badge keep them visibly distinct from both the deterministic rules and
the 5 known, severity-fixed categories.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Level = Literal["LOW", "MEDIUM", "HIGH"]

#: The 5 categories RQ7 originally scoped this approach to (DESIGN.md): generalized versions of
#: the rules packages/core implements for Prisma, judged here across any ORM or raw SQL. A
#: Candidate's rule_id is not restricted to these — see the module docstring.
KNOWN_RULE_IDS = frozenset(
    {
        "N_PLUS_ONE_IN_LOOP",
        "MISSING_INDEX_ON_FILTERED_FIELD",
        "UNBOUNDED_MUTATION",
        "SEQUENTIAL_INDEPENDENT_AWAITS",
        "MISSING_PAGINATION",
    }
)
#: Kept as a type alias, not a Literal, now that rule_id also carries model-proposed categories.
RuleId = str

SEVERITY_BY_RULE: dict[RuleId, Level] = {
    "N_PLUS_ONE_IN_LOOP": "HIGH",
    "MISSING_INDEX_ON_FILTERED_FIELD": "HIGH",
    "UNBOUNDED_MUTATION": "HIGH",
    "SEQUENTIAL_INDEPENDENT_AWAITS": "MEDIUM",
    "MISSING_PAGINATION": "MEDIUM",
}

MAX_TEXT = 2000
MAX_SPAN = 4000
MAX_RULE_ID = 60
MAX_TITLE = 100

#: A proposed category id: SCREAMING_SNAKE_CASE, matching the shape of the 5 known ones.
_RULE_ID_PATTERN = r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$"


class Candidate(BaseModel):
    """The Discoverer's output: one claim about one `CodeWindow`.

    `rule_id` may be one of `KNOWN_RULE_IDS` or a new category the Discoverer proposes — in the
    latter case `severity` and `title` are required, since there is no fixed table to fall back
    to (see the module docstring).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    matches: bool
    rule_id: str | None = Field(default=None, max_length=MAX_RULE_ID, pattern=_RULE_ID_PATTERN)
    #: Only meaningful, and only trusted, when rule_id is not one of KNOWN_RULE_IDS.
    severity: Level | None = None
    #: A short human title for a proposed category; ignored for a known one (pipeline.py derives
    #: its title from the fixed rule_id instead, the same way it always has).
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    reasoning: str = Field(default="", max_length=MAX_TEXT)
    #: The exact span of code the claim is about, quoted back by the model.
    cited_span: str = Field(default="", max_length=MAX_SPAN)

    @model_validator(mode="after")
    def _a_match_names_its_rule(self) -> "Candidate":
        if not self.matches:
            return self
        if self.rule_id is None:
            raise ValueError("a match must name which rule_id it matches")
        if self.rule_id not in KNOWN_RULE_IDS:
            if self.severity is None:
                raise ValueError(f"proposed category {self.rule_id!r} must include a severity")
            if not self.title:
                raise ValueError(f"proposed category {self.rule_id!r} must include a title")
        return self


class Verdict(BaseModel):
    """The Verifier's output: independent confirmation of one `Candidate`, nothing more.

    The Verifier is never shown the Discoverer's `reasoning` (see `prompt.verifier_user`), only
    the same code and the bare claim — so confirming is a second, independent judgment, not a
    rubber stamp.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    confirmed: bool
    #: True means: it holds, but less certainly than a typical case of this category.
    downgrade: bool = False
    reasoning: str = Field(default="", max_length=MAX_TEXT)

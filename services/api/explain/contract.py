"""What the explanation layer returns: four text fields, and nothing else.

`extra="forbid"` is the structural guard. A model reply that carries a `severity`, `confidence`,
`ruleId` or any other key does not validate, so it cannot be applied to a finding: there is no
field to receive it. The layer also never holds the finding it explains (see projection.py).

Four fields instead of two (issue/root_cause/impact/recommendation, not a single "explanation"
blob) so the reader gets the same shape every time: what is happening, why, what it would cost
to ignore, and what to do — not a different essay structure per finding. Each is still just
text: splitting it into more fields widens what the model is asked to say, not what it is
allowed to touch.
"""

from pydantic import BaseModel, ConfigDict, Field

MAX_TEXT = 1200


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    #: What is happening, in plain terms — the reader's first "oh, I see" moment.
    issue: str = Field(min_length=1, max_length=MAX_TEXT)
    #: The mechanism: why the code evidence produces this problem.
    root_cause: str = Field(min_length=1, max_length=MAX_TEXT)
    #: What it costs to leave unaddressed — concretely, from the evidence, not a worst-case guess.
    impact: str = Field(min_length=1, max_length=MAX_TEXT)
    #: A specific next step, consistent with the evidence and any suggested fix already given.
    recommendation: str = Field(min_length=1, max_length=MAX_TEXT)

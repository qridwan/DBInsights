"""The unit both agents judge: one call site, already located.

M9.2 is responsible for producing these (finding candidate call sites across any ORM/SQL and
sizing the surrounding window). Everything in this package downstream of discovery takes a
`CodeWindow` as given.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CodeWindow:
    """One pre-located call site and the context shown to both agents.

    `enclosing_function` and `call_text` are what the fingerprint is derived from (see
    `pipeline._fingerprint`) — never anything either agent writes, so the fingerprint stays
    stable across runs even though the agents' own wording does not. `start_line`/`end_line`
    place the finding in the file but, per `CLAUDE.md`, never feed the fingerprint itself.
    """

    #: Repo-relative path.
    file: str
    start_line: int
    end_line: int
    #: Name of the function/method the call site sits in; "" if at module scope.
    enclosing_function: str
    #: The call expression itself, source text, not reformatted.
    call_text: str
    #: The surrounding code shown to the agents for context (wider than call_text alone).
    window_text: str

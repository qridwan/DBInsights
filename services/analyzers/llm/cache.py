"""Caches Discoverer/Verifier results by (prompt version, model, role, the exact message that
role was sent) — the single biggest cost lever available: re-running an AI scan over a project
where most files are unchanged should cost almost nothing, the same idea `api/explain/cache.py`
applies to the explanation layer. A cache hit never calls `Provider.complete()`, so it costs no
tokens.

`PROMPT_VERSION` must be bumped whenever `prompt.py`'s wording changes meaningfully enough that
an old cached answer should no longer be trusted — a stale version is a correctness bug, not a
savings opportunity, so caching is never allowed to quietly outlive the prompt it answered.
"""

import hashlib
from typing import Protocol

from .contract import Candidate, Verdict

#: v2: the Discoverer may now also propose a novel category (contract.py, prompt.py) instead of
#: being limited to the 5 known ones — a meaningfully different prompt, so v1 answers (which
#: never had that option) must not be reused as if they had considered it.
PROMPT_VERSION = "v2"


def cache_key(role: str, model: str, message: str) -> str:
    """`message` should be the exact user-turn text that role is sent (`pipeline.run_cached`
    passes `discoverer_user(window)`/`verifier_user(window, candidate)`, never a hand-picked
    subset of a window's fields) — correct by construction, since whatever the prompt actually
    depends on is right there in the string being hashed."""
    parts = [PROMPT_VERSION, model, role, message]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


class ResultCache(Protocol):
    def get_candidate(self, key: str) -> Candidate | None: ...
    def put_candidate(self, key: str, value: Candidate) -> None: ...
    def get_verdict(self, key: str) -> Verdict | None: ...
    def put_verdict(self, key: str, value: Verdict) -> None: ...


class MemoryResultCache:
    """Process-lifetime cache — fine for a CLI run or a test; `api/dashboard` uses a
    Postgres-backed one instead so a cache hit survives across separate "Run AI scan" clicks."""

    def __init__(self) -> None:
        self._candidates: dict[str, Candidate] = {}
        self._verdicts: dict[str, Verdict] = {}
        #: Hits/misses per kind, for callers that want to report cache effectiveness.
        self.hits = 0
        self.misses = 0

    def get_candidate(self, key: str) -> Candidate | None:
        found = self._candidates.get(key)
        if found is None:
            self.misses += 1
        else:
            self.hits += 1
        return found

    def put_candidate(self, key: str, value: Candidate) -> None:
        self._candidates[key] = value

    def get_verdict(self, key: str) -> Verdict | None:
        found = self._verdicts.get(key)
        if found is None:
            self.misses += 1
        else:
            self.hits += 1
        return found

    def put_verdict(self, key: str, value: Verdict) -> None:
        self._verdicts[key] = value

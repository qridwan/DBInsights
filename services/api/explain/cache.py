"""Explanation cache, keyed by (ruleId, hash(evidence)).

Identical findings in different places share one model call. A cached entry is used only if it
was produced under the same prompt version and model; anything else counts as a miss, so
changing either invalidates the cache without deleting anything.
"""

import hashlib
import json
from dataclasses import asdict
from typing import Protocol

from api.dbconn import ReconnectingConnection

from .contract import Explanation
from .projection import FindingView


def evidence_hash(view: FindingView) -> str:
    canonical = json.dumps(
        [asdict(e) for e in view.evidence], sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class ExplanationCache(Protocol):
    def get(self, rule_id: str, digest: str, version: str) -> Explanation | None: ...

    def put(self, rule_id: str, digest: str, version: str, explanation: Explanation) -> None: ...


class MemoryCache:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], tuple[str, Explanation]] = {}

    def get(self, rule_id: str, digest: str, version: str) -> Explanation | None:
        held = self._items.get((rule_id, digest))
        return held[1] if held and held[0] == version else None

    def put(self, rule_id: str, digest: str, version: str, explanation: Explanation) -> None:
        self._items[(rule_id, digest)] = (version, explanation)


SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS explain;
CREATE TABLE IF NOT EXISTS explain.cache (
  rule_id        text NOT NULL,
  evidence_hash  text NOT NULL,
  version        text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (rule_id, evidence_hash)
);
-- The whole Explanation as JSON: one column to migrate, not one per field, the next time that
-- contract's shape changes (it already has once: explanation/recommendation -> issue/root_cause/
-- impact/recommendation). Old rows get a NULL payload rather than a backfill; get() below treats
-- that the same as a miss, so they just recompute instead of ever being read as (invalid) text.
ALTER TABLE explain.cache ADD COLUMN IF NOT EXISTS payload jsonb;
ALTER TABLE explain.cache DROP COLUMN IF EXISTS explanation;
ALTER TABLE explain.cache DROP COLUMN IF EXISTS recommendation;
"""


class PostgresCache:
    def __init__(self, database_url: str) -> None:
        self.conn = ReconnectingConnection(database_url)
        self.conn.execute(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def get(self, rule_id: str, digest: str, version: str) -> Explanation | None:
        row = self.conn.execute(
            "SELECT payload FROM explain.cache "
            "WHERE rule_id = %s AND evidence_hash = %s AND version = %s",
            (rule_id, digest, version),
        ).fetchone()
        if row is None or row["payload"] is None:
            return None
        return Explanation(**row["payload"])

    def put(self, rule_id: str, digest: str, version: str, explanation: Explanation) -> None:
        self.conn.execute(
            """INSERT INTO explain.cache (rule_id, evidence_hash, version, payload)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (rule_id, evidence_hash) DO UPDATE SET version = EXCLUDED.version,
                 payload = EXCLUDED.payload, created_at = clock_timestamp()""",
            (rule_id, digest, version, json.dumps(explanation.model_dump())),
        )

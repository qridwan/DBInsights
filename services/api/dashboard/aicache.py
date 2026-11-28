"""Postgres-backed `ResultCache` (analyzers/llm/cache.py) for the live dashboard: a cache hit
survives across separate "Run AI scan" clicks and API restarts, not just within one process —
the actual mechanism behind minimizing repeat spend on a project that hasn't changed much.
"""

import json
from typing import Any

from analyzers.llm.contract import Candidate, Verdict
from api.dbconn import ReconnectingConnection

SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS ai_scan;
CREATE TABLE IF NOT EXISTS ai_scan.cache (
  cache_key  text PRIMARY KEY,
  kind       text NOT NULL CHECK (kind IN ('candidate', 'verdict')),
  payload    jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
"""


class PostgresResultCache:
    def __init__(self, database_url: str) -> None:
        self.conn = ReconnectingConnection(database_url)
        self.conn.execute(SCHEMA_SQL)
        #: For the ai_scan summary (aiscan.py) to report alongside token usage.
        self.hits = 0
        self.misses = 0

    def close(self) -> None:
        self.conn.close()

    def get_candidate(self, key: str) -> Candidate | None:
        payload = self._get(key, "candidate")
        return Candidate.model_validate(payload) if payload is not None else None

    def put_candidate(self, key: str, value: Candidate) -> None:
        self._put(key, "candidate", value.model_dump(mode="json"))

    def get_verdict(self, key: str) -> Verdict | None:
        payload = self._get(key, "verdict")
        return Verdict.model_validate(payload) if payload is not None else None

    def put_verdict(self, key: str, value: Verdict) -> None:
        self._put(key, "verdict", value.model_dump(mode="json"))

    def _get(self, key: str, kind: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT payload FROM ai_scan.cache WHERE cache_key = %s AND kind = %s", (key, kind)
        ).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        return row["payload"]

    def _put(self, key: str, kind: str, payload: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO ai_scan.cache (cache_key, kind, payload) VALUES (%s, %s, %s)"
            " ON CONFLICT (cache_key) DO UPDATE SET payload = EXCLUDED.payload",
            (key, kind, json.dumps(payload)),
        )

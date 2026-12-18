"""Scans in Postgres (schema `dashboard`).

A scan stores the correlated findings it produced, and snapshots of the query-analytics,
data-quality and schema views taken at the same moment, so every page of the dashboard describes
one scan and trends across scans are just rows.
"""

import json
from typing import Any

from api.dbconn import ReconnectingConnection

SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS dashboard;

CREATE TABLE IF NOT EXISTS dashboard.scan (
  scan_id         uuid PRIMARY KEY,
  app             text NOT NULL,
  started_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  finished_at     timestamptz,
  status          text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'failed')),
  error           text,
  layers          jsonb NOT NULL,
  layer_seconds   jsonb,
  load_session    uuid,
  git_commit      text,
  git_dirty       boolean,
  query_analytics jsonb,
  data_quality    jsonb,
  schema_view     jsonb
);
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'app';
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS source jsonb;
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS owner_id uuid;
-- Layers finished so far, appended to live while a scan runs in the background, so a client
-- polling GET /v1/scans/{id} can show real step-by-step progress instead of only start/finish.
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS progress jsonb NOT NULL DEFAULT '[]'::jsonb;
CREATE INDEX IF NOT EXISTS scan_owner_idx ON dashboard.scan (owner_id, app, started_at);
CREATE INDEX IF NOT EXISTS scan_app_started_idx ON dashboard.scan (app, started_at);

CREATE TABLE IF NOT EXISTS dashboard.finding (
  scan_id       uuid NOT NULL REFERENCES dashboard.scan (scan_id) ON DELETE CASCADE,
  finding_id    text NOT NULL,
  rule_id       text NOT NULL,
  severity      text NOT NULL,
  confidence    text NOT NULL,
  file          text NOT NULL,
  line          integer NOT NULL,
  end_line      integer,
  title         text NOT NULL,
  body          text NOT NULL,
  evidence      jsonb NOT NULL,
  layers        jsonb NOT NULL,
  suggested_fix text,
  fingerprint   text NOT NULL,
  PRIMARY KEY (scan_id, finding_id)
);
-- NULL means a packages/core rule (static); 'llm' means Approach D, added after the scan
-- finished via add_findings() (see analyzers/finding.py's `detector` field).
ALTER TABLE dashboard.finding ADD COLUMN IF NOT EXISTS detector text;
-- Audit trail for an AI pass added to this scan: provider, model, usage, cost, timestamp.
-- Deliberately not folded into `layers`, which names the deterministic evidence sources
-- (STATIC_SOURCE, SQL, DECLARED_SCHEMA, ...) a finding's evidence came from.
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS ai_scan jsonb;
-- Live while an AI scan (Approach D) runs in the background, one call site at a time, so a
-- client polling GET /v1/scans/{id} can show a real "N of M judged" bar. NULL before the first
-- run and again once one finishes — the finished result lives in `ai_scan` above, not here.
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS ai_scan_status text
  CHECK (ai_scan_status IN ('running', 'failed'));
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS ai_scan_total integer;
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS ai_scan_done integer;
ALTER TABLE dashboard.scan ADD COLUMN IF NOT EXISTS ai_scan_error text;

-- Triage state for a finding, keyed by (app, fingerprint) rather than (scan_id, finding_id) so it
-- survives re-scans: the same bug keeps its status and note even though every re-scan assigns it
-- a fresh finding_id in a fresh scan row.
CREATE TABLE IF NOT EXISTS dashboard.finding_status (
  app         text NOT NULL,
  fingerprint text NOT NULL,
  status      text NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved', 'wont_fix')),
  note        text,
  updated_by  uuid,
  updated_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (app, fingerprint)
);
"""

SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}

# Who may see a scan. A scanned project is private to whoever scanned it. A scan of a built-in app
# is visible to the person who ran it, plus older scans that predate accounts (no owner), which
# stay visible to everyone as shared samples.
VISIBLE = "(s.owner_id = %(viewer)s::uuid OR (s.owner_id IS NULL AND s.kind = 'app'))"


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


class ScanStore:
    def __init__(self, database_url: str) -> None:
        self.conn = ReconnectingConnection(database_url)
        self.conn.execute(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def start(
        self,
        scan_id: str,
        app: str,
        layers: list[str],
        state: dict[str, Any],
        kind: str = "app",
        source: dict[str, Any] | None = None,
        owner_id: str | None = None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO dashboard.scan"
            " (scan_id, app, layers, git_commit, git_dirty, kind, source, owner_id)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                scan_id,
                app,
                _json(layers),
                state["commit"],
                state["dirty"],
                kind,
                _json(source) if source is not None else None,
                owner_id,
            ),
        )

    def set_source(self, scan_id: str, source: dict[str, Any]) -> None:
        self.conn.execute(
            "UPDATE dashboard.scan SET source = %s WHERE scan_id = %s", (_json(source), scan_id)
        )

    def projects(self, viewer: str) -> list[dict[str, Any]]:
        """The latest scan of each project this user has scanned. Projects are never shared."""
        return self.conn.execute(
            """SELECT DISTINCT ON (app) app, scan_id, source, started_at
               FROM dashboard.scan WHERE kind = 'project' AND owner_id = %s::uuid
               ORDER BY app, started_at DESC""",
            (viewer,),
        ).fetchall()

    def claim_legacy_projects(self, owner_id: str) -> int:
        """Give the projects scanned before accounts existed to the first account (the operator)."""
        return self.conn.execute(
            "UPDATE dashboard.scan SET owner_id = %s::uuid"
            " WHERE kind = 'project' AND owner_id IS NULL",
            (owner_id,),
        ).rowcount

    def delete_project(self, owner_id: str, name: str) -> int:
        return self.conn.execute(
            "DELETE FROM dashboard.scan"
            " WHERE kind = 'project' AND owner_id = %s::uuid AND app = %s",
            (owner_id, name),
        ).rowcount

    def fail(self, scan_id: str, error: str) -> None:
        self.conn.execute(
            "UPDATE dashboard.scan SET status = 'failed', error = %s,"
            " finished_at = clock_timestamp() WHERE scan_id = %s",
            (error[:2000], scan_id),
        )

    def append_scan_progress(self, scan_id: str, layer: str, seconds: float) -> None:
        """One more layer finished, while the scan is still running in the background."""
        self.conn.execute(
            "UPDATE dashboard.scan SET progress = progress || %s::jsonb WHERE scan_id = %s",
            (_json([{"layer": layer, "seconds": seconds}]), scan_id),
        )

    def finish(
        self,
        scan_id: str,
        *,
        findings: list[dict[str, Any]],
        layer_seconds: dict[str, float],
        load_session: str | None,
        query_analytics: Any,
        data_quality: Any,
        schema_view: Any,
    ) -> None:
        ordered = sorted(
            findings,
            key=lambda f: (SEVERITY_ORDER[f["severity"]], f["file"], f["line"], f["ruleId"]),
        )
        live = self.conn.live()
        with live.transaction(), live.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO dashboard.finding (scan_id, finding_id, rule_id, severity,
                     confidence, file, line, end_line, title, body, evidence, layers,
                     suggested_fix, fingerprint, detector)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        scan_id,
                        f"F{n:03d}",
                        f["ruleId"],
                        f["severity"],
                        f["confidence"],
                        f["file"],
                        f["line"],
                        f.get("endLine"),
                        f["title"],
                        f["body"],
                        _json(f["evidence"]),
                        _json(sorted({e["source"] for e in f["evidence"]})),
                        f.get("suggestedFix"),
                        f["fingerprint"],
                        f.get("detector"),
                    )
                    for n, f in enumerate(ordered, 1)
                ],
            )
            cursor.execute(
                """UPDATE dashboard.scan SET status = 'ok', finished_at = clock_timestamp(),
                     layer_seconds = %s, load_session = %s, query_analytics = %s,
                     data_quality = %s, schema_view = %s WHERE scan_id = %s""",
                (
                    _json(layer_seconds),
                    load_session,
                    _json(query_analytics),
                    _json(data_quality),
                    _json(schema_view),
                    scan_id,
                ),
            )

    def add_findings(
        self, scan_id: str, findings: list[dict[str, Any]], ai_scan: dict[str, Any]
    ) -> int:
        """Appends more findings to an already-finished scan — the AI pass (Approach D),
        run as a deliberate, separate step after the scan's own findings already exist.

        Numbering continues from the scan's current highest finding_id so no id is ever
        reused. `ai_scan` is recorded on the scan row as a plain audit trail (provider, model,
        usage, cost, when it ran) — metadata about the pass, not evidence about a finding, and
        recorded even when `findings` is empty: a real AI scan that confirmed nothing is still a
        real AI scan, not indistinguishable from one that never ran at all.
        """
        live = self.conn.live()
        with live.transaction(), live.cursor() as cursor:
            cursor.execute(
                "UPDATE dashboard.scan SET ai_scan = %s,"
                " ai_scan_status = NULL, ai_scan_error = NULL WHERE scan_id = %s",
                (_json(ai_scan), scan_id),
            )
            if not findings:
                return 0
            cursor.execute(
                "SELECT finding_id FROM dashboard.finding WHERE scan_id = %s"
                " ORDER BY finding_id DESC LIMIT 1",
                (scan_id,),
            )
            last = cursor.fetchone()
            start = int(last["finding_id"][1:]) + 1 if last else 1
            cursor.executemany(
                """INSERT INTO dashboard.finding (scan_id, finding_id, rule_id, severity,
                     confidence, file, line, end_line, title, body, evidence, layers,
                     suggested_fix, fingerprint, detector)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        scan_id,
                        f"F{n:03d}",
                        f["ruleId"],
                        f["severity"],
                        f["confidence"],
                        f["file"],
                        f["line"],
                        f.get("endLine"),
                        f["title"],
                        f["body"],
                        _json(f["evidence"]),
                        _json(sorted({e["source"] for e in f["evidence"]})),
                        f.get("suggestedFix"),
                        f["fingerprint"],
                        f.get("detector"),
                    )
                    for n, f in enumerate(findings, start)
                ],
            )
        return len(findings)

    def start_ai_scan(self, scan_id: str, total: int) -> None:
        """Call sites discovered, before judging any of them — the frontend's progress bar's
        denominator is known from the very first poll."""
        self.conn.execute(
            "UPDATE dashboard.scan SET ai_scan_status = 'running', ai_scan_total = %s,"
            " ai_scan_done = 0, ai_scan_error = NULL WHERE scan_id = %s",
            (total, scan_id),
        )

    def bump_ai_scan_progress(self, scan_id: str) -> None:
        """One more call site judged, while the AI scan is still running in the background."""
        self.conn.execute(
            "UPDATE dashboard.scan SET ai_scan_done = ai_scan_done + 1 WHERE scan_id = %s",
            (scan_id,),
        )

    def fail_ai_scan(self, scan_id: str, error: str) -> None:
        self.conn.execute(
            "UPDATE dashboard.scan SET ai_scan_status = 'failed', ai_scan_error = %s"
            " WHERE scan_id = %s",
            (error[:2000], scan_id),
        )

    # ---- reads ------------------------------------------------------------

    def scans(
        self, app: str | None = None, limit: int = 50, *, viewer: str
    ) -> list[dict[str, Any]]:
        return self.conn.execute(
            f"""SELECT s.scan_id, s.app, s.started_at, s.finished_at, s.status, s.error, s.layers,
                      s.git_commit, s.git_dirty, s.kind,
                      count(f.*) FILTER (WHERE f.severity = 'HIGH')   AS high,
                      count(f.*) FILTER (WHERE f.severity = 'MEDIUM') AS medium,
                      count(f.*) FILTER (WHERE f.severity = 'LOW')    AS low,
                      count(f.*)                                       AS total
               FROM dashboard.scan s LEFT JOIN dashboard.finding f USING (scan_id)
               WHERE (%(app)s::text IS NULL OR s.app = %(app)s) AND {VISIBLE}
               GROUP BY s.scan_id ORDER BY s.started_at DESC LIMIT %(limit)s""",
            {"app": app, "limit": limit, "viewer": viewer},
        ).fetchall()

    def scan(self, scan_id: str, *, viewer: str) -> dict[str, Any] | None:
        """The scan, or None if it does not exist or is not this user's to see."""
        return self.conn.execute(
            f"SELECT s.* FROM dashboard.scan s WHERE s.scan_id = %(id)s::uuid AND {VISIBLE}",
            {"id": scan_id, "viewer": viewer},
        ).fetchone()

    def latest_scan_id(self, app: str, *, viewer: str) -> str | None:
        row = self.conn.execute(
            "SELECT s.scan_id FROM dashboard.scan s"
            f" WHERE s.app = %(app)s AND s.status = 'ok' AND {VISIBLE}"
            " ORDER BY s.started_at DESC LIMIT 1",
            {"app": app, "viewer": viewer},
        ).fetchone()
        return str(row["scan_id"]) if row else None

    #: Shared by findings()/finding(): the finding row plus its (app, fingerprint)-keyed triage
    #: state, defaulting status to 'open' for a finding nobody has touched yet.
    _FINDING_SELECT = """
        SELECT f.*,
               -- When this finding was produced: an AI finding when its AI pass ran (added to
               -- the scan afterward), every other finding when the scan itself finished.
               CASE WHEN f.detector = 'llm' AND s.ai_scan ? 'ranAt'
                    THEN (s.ai_scan->>'ranAt')::timestamptz
                    ELSE coalesce(s.finished_at, s.started_at)
               END AS scanned_at,
               coalesce(fs.status, 'open') AS status,
               fs.note AS note,
               fs.updated_at AS status_updated_at,
               u.name AS status_updated_by_name,
               u.email AS status_updated_by_email
        FROM dashboard.finding f
        JOIN dashboard.scan s USING (scan_id)
        LEFT JOIN dashboard.finding_status fs ON fs.app = s.app AND fs.fingerprint = f.fingerprint
        LEFT JOIN dashboard.app_user u ON u.user_id = fs.updated_by
    """

    def findings(self, scan_id: str) -> list[dict[str, Any]]:
        return self.conn.execute(
            f"{self._FINDING_SELECT} WHERE f.scan_id = %s ORDER BY f.finding_id", (scan_id,)
        ).fetchall()

    def finding(self, scan_id: str, finding_id: str) -> dict[str, Any] | None:
        return self.conn.execute(
            f"{self._FINDING_SELECT} WHERE f.scan_id = %s AND f.finding_id = %s",
            (scan_id, finding_id),
        ).fetchone()

    def set_finding_status(
        self, app: str, fingerprint: str, status: str, note: str | None, updated_by: str
    ) -> dict[str, Any]:
        """Upserts the triage state for every finding with this (app, fingerprint) — the same bug
        across every scan of this project, past and future, not just the one finding being viewed
        right now."""
        row = self.conn.execute(
            """INSERT INTO dashboard.finding_status (app, fingerprint, status, note, updated_by)
               VALUES (%s, %s, %s, %s, %s::uuid)
               ON CONFLICT (app, fingerprint) DO UPDATE SET
                 status = EXCLUDED.status, note = EXCLUDED.note,
                 updated_by = EXCLUDED.updated_by, updated_at = clock_timestamp()
               RETURNING status, note, updated_at""",
            (app, fingerprint, status, note, updated_by),
        ).fetchone()
        assert row is not None
        return row

import copy
import os
import time
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from api.dashboard import app as dashboard
from api.dashboard.store import ScanStore
from tests.api.auth_fakes import make, sign_in

SCAN = str(uuid.uuid4())


def row(fid, rule, severity, confidence, layers, **over):
    base = {
        "scan_id": SCAN,
        "finding_id": fid,
        "rule_id": rule,
        "severity": severity,
        "confidence": confidence,
        "file": "src/a.ts",
        "line": 10,
        "end_line": None,
        "title": f"{rule} finding",
        "body": "body",
        "evidence": [{"source": layer, "description": f"from {layer}"} for layer in layers],
        "layers": layers,
        "suggested_fix": None,
        "fingerprint": f"fp-{fid}",
        "status": "open",
        "note": None,
    }
    base.update(over)
    return base


ROWS = [
    row("F001", "N_PLUS_ONE_IN_LOOP", "HIGH", "HIGH", ["STATIC_SOURCE", "RUNTIME", "SQL"]),
    row("F002", "MISSING_PAGINATION", "MEDIUM", "MEDIUM", ["STATIC_SOURCE"]),
    row("F003", "NULL_SPIKE", "MEDIUM", "LOW", ["DATA_QUALITY"]),
]


class FakeStore:
    def __init__(self):
        self.rows = copy.deepcopy(ROWS)
        self.scan_row = {
            "scan_id": SCAN,
            "app": "ecommerce",
            "started_at": datetime(2026, 9, 26, tzinfo=UTC),
            "finished_at": datetime(2026, 9, 26, tzinfo=UTC),
            "status": "ok",
            "error": None,
            "layers": ["static_orm"],
            "layer_seconds": {"static_orm": 1.0},
            "progress": [{"layer": "static_orm", "seconds": 1.0}],
            "ai_scan": None,
            "ai_scan_status": None,
            "ai_scan_total": None,
            "ai_scan_done": None,
            "ai_scan_error": None,
            "git_commit": "abc",
            "git_dirty": False,
            "query_analytics": {"statements": 3},
            "data_quality": [{"table": "T"}],
            "schema_view": {"declared": [], "actual": []},
            "kind": "app",
            "source": None,
        }
        self.project_rows = []

    def projects(self, viewer=None):
        return self.project_rows

    def scans(self, app=None, limit=50, viewer=None):
        counts = {"high": 1, "medium": 2, "low": 0, "total": 3}
        return [
            {**{k: self.scan_row[k] for k in ("scan_id", "app", "started_at", "status")}, **counts}
        ]

    def scan(self, scan_id, viewer=None):
        if scan_id != SCAN:
            if scan_id == "not-a-uuid":
                raise ValueError("bad uuid")
            return None
        return self.scan_row

    def findings(self, scan_id):
        return self.rows

    def finding(self, scan_id, finding_id):
        return next((r for r in self.rows if r["finding_id"] == finding_id), None)

    def set_finding_status(self, app, fingerprint, status, note, updated_by):
        updated_at = datetime.now(UTC)
        for r in self.rows:
            if r["fingerprint"] == fingerprint:
                r["status"] = status
                r["note"] = note
        return {"status": status, "note": note, "updated_at": updated_at}


@pytest.fixture
def client():
    service, _, mail, _ = make()
    dashboard.app.state.store = FakeStore()
    dashboard.app.state.auth = service
    dashboard.app.state.__dict__.pop("explainer", None)
    with TestClient(dashboard.app, headers=sign_in(service, mail, "tester@example.com")) as c:
        yield c


def test_findings_are_filterable_by_severity_confidence_rule_and_layer(client):
    def ids(query):
        return [f["finding_id"] for f in client.get(f"/v1/scans/{SCAN}/findings?{query}").json()]

    assert ids("") == ["F001", "F002", "F003"]
    assert ids("severity=high") == ["F001"]
    assert ids("severity=MEDIUM") == ["F002", "F003"]
    assert ids("confidence=low") == ["F003"]
    assert ids("rule=MISSING_PAGINATION") == ["F002"]
    assert ids("layer=runtime") == ["F001"]
    assert ids("severity=medium&layer=data_quality") == ["F003"]
    assert ids("severity=high&rule=NULL_SPIKE") == []


def test_a_finding_is_served_exactly_as_stored_with_its_evidence_layers_labelled(client):
    served = client.get(f"/v1/scans/{SCAN}/findings/F001").json()
    stored = ROWS[0]
    assert served == stored
    assert {e["source"] for e in served["evidence"]} == set(served["layers"])


def test_reading_findings_never_changes_them(client):
    before = copy.deepcopy(client.app.state.store.rows)
    client.get(f"/v1/scans/{SCAN}/findings")
    client.get(f"/v1/scans/{SCAN}/findings/F002")
    assert client.app.state.store.rows == before


def test_unknown_things_are_404(client):
    assert client.get("/v1/scans/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/v1/scans/not-a-uuid/findings").status_code == 404
    assert client.get(f"/v1/scans/{SCAN}/findings/F999").status_code == 404
    assert client.get("/v1/apps/no-such-app/scans").status_code == 404
    assert client.post("/v1/apps/no-such-app/scans").status_code == 404


def test_the_snapshots_are_served_per_scan(client):
    assert client.get(f"/v1/scans/{SCAN}/queries").json() == {"statements": 3}
    assert client.get(f"/v1/scans/{SCAN}/data-quality").json() == [{"table": "T"}]
    assert client.get(f"/v1/scans/{SCAN}/schema").json() == {"declared": [], "actual": []}


def test_the_summary_carries_counts_and_layer_timings(client):
    summary = client.get(f"/v1/scans/{SCAN}").json()
    assert summary["counts"] == {"high": 1, "medium": 2, "low": 0, "total": 3}
    assert summary["layer_seconds"] == {"static_orm": 1.0}
    assert summary["progress"] == [{"layer": "static_orm", "seconds": 1.0}]


def test_starting_a_scan_returns_as_soon_as_the_scan_row_exists_not_after_it_finishes(
    client, monkeypatch
):
    """The scan itself keeps running on a background thread — this is what lets the frontend
    poll GET /v1/scans/{id} for live progress instead of blocking on one long request."""

    def fake_run_scan(app_name, store, owner_id, *, scan_id, ready):
        ready.set()  # only the DB row needs to exist before the HTTP response returns
        time.sleep(0.05)  # the rest of the "scan" keeps going after that
        return scan_id

    monkeypatch.setattr(dashboard, "run_scan", fake_run_scan)
    response = client.post("/v1/apps/ecommerce/scans")
    assert response.status_code == 201
    assert "scan_id" in response.json()
    # the lock was still held by the (still-sleeping) background thread the instant we returned
    assert not dashboard._scan_lock.acquire(blocking=False)
    time.sleep(0.1)
    # ...and is released once that background thread finishes
    assert dashboard._scan_lock.acquire(blocking=False)
    dashboard._scan_lock.release()


def test_the_explanation_is_unavailable_not_broken_without_either_key(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    response = client.get(f"/v1/scans/{SCAN}/findings/F001/explanation")
    detail = response.json()["detail"]
    assert response.status_code == 503
    assert "ANTHROPIC_API_KEY" in detail and "DEEPSEEK_API_KEY" in detail


def test_the_explanation_layer_falls_back_to_deepseek_when_only_that_key_is_set(
    client, monkeypatch
):
    calls = []

    class FakeDeepSeekLLM:
        def __init__(self):
            calls.append("deepseek")
            self.name = "deepseek-chat"

        def complete(self, system, user):
            return '{"issue": "e", "root_cause": "rc", "impact": "i", "recommendation": "r"}'

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.setattr(dashboard, "DeepSeekLLM", FakeDeepSeekLLM)
    dashboard.app.state.__dict__.pop("explainer", None)

    response = client.get(f"/v1/scans/{SCAN}/findings/F001/explanation")
    assert response.status_code == 200
    assert calls == ["deepseek"]


def test_an_explanation_never_alters_the_stored_finding(client):
    from api.explain import Explainer

    class Fake:
        name = "fake"

        def complete(self, system, user):
            return '{"issue": "e", "root_cause": "rc", "impact": "i", "recommendation": "r"}'

    client.app.state.explainer = Explainer(Fake())
    before = copy.deepcopy(client.app.state.store.rows)
    response = client.get(f"/v1/scans/{SCAN}/findings/F001/explanation")
    assert response.status_code == 200
    assert response.json() == {
        "issue": "e",
        "root_cause": "rc",
        "impact": "i",
        "recommendation": "r",
    }
    assert client.app.state.store.rows == before


def test_the_cached_explanation_route_is_404_before_anything_was_ever_explained(client):
    from api.explain import Explainer

    class Fake:
        name = "fake"

        def complete(self, system, user):
            return '{"issue": "e", "root_cause": "rc", "impact": "i", "recommendation": "r"}'

    # A fresh, test-local MemoryCache — not the real Postgres-backed one `_explainer()` would
    # build lazily, which is shared with every other test (and real usage) and could already
    # have F001's fixed evidence cached from somewhere else entirely.
    client.app.state.explainer = Explainer(Fake())
    response = client.get(f"/v1/scans/{SCAN}/findings/F001/explanation/cached")
    assert response.status_code == 404


def test_the_cached_explanation_route_returns_it_without_another_model_call(client):
    from api.explain import Explainer

    calls = []

    class Fake:
        name = "fake"

        def complete(self, system, user):
            calls.append(1)
            return '{"issue": "e", "root_cause": "rc", "impact": "i", "recommendation": "r"}'

    client.app.state.explainer = Explainer(Fake())
    client.get(f"/v1/scans/{SCAN}/findings/F001/explanation")  # generates and saves it
    assert len(calls) == 1

    response = client.get(f"/v1/scans/{SCAN}/findings/F001/explanation/cached")
    assert response.status_code == 200
    assert response.json()["issue"] == "e"
    assert len(calls) == 1, "peeking at a saved explanation must never call the model again"


def test_findings_are_filterable_by_status(client):
    def ids(query):
        return [f["finding_id"] for f in client.get(f"/v1/scans/{SCAN}/findings?{query}").json()]

    client.patch(f"/v1/scans/{SCAN}/findings/F002/status", json={"status": "resolved"})
    assert ids("status=resolved") == ["F002"]
    assert ids("status=open") == ["F001", "F003"]


def test_a_findings_status_and_note_can_be_set_and_persist_across_other_scans_findings(client):
    response = client.patch(
        f"/v1/scans/{SCAN}/findings/F001/status",
        json={"status": "in_progress", "note": "working on it"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    assert response.json()["note"] == "working on it"

    served = client.get(f"/v1/scans/{SCAN}/findings/F001").json()
    assert served["status"] == "in_progress"
    assert served["note"] == "working on it"

    # a sibling finding with a different fingerprint is untouched
    assert client.get(f"/v1/scans/{SCAN}/findings/F002").json()["status"] == "open"


def test_an_unknown_status_value_is_rejected(client):
    response = client.patch(f"/v1/scans/{SCAN}/findings/F001/status", json={"status": "done"})
    assert response.status_code == 422


def test_setting_status_on_an_unknown_finding_is_404(client):
    response = client.patch(f"/v1/scans/{SCAN}/findings/F999/status", json={"status": "resolved"})
    assert response.status_code == 404


def test_only_one_scan_runs_at_a_time(client):
    assert dashboard._scan_lock.acquire(blocking=False)
    try:
        assert client.post("/v1/apps/ecommerce/scans").status_code == 409
    finally:
        dashboard._scan_lock.release()


# ---- the real store (needs the results database) ----------------------------------------------


def test_scan_store_round_trip():
    url = os.environ.get("DBINSIGHT_TEST_DATABASE_URL") or os.environ.get(
        "DBINSIGHT_RESULTS_DATABASE_URL"
    )
    if not url:
        pytest.skip("no database configured")
    try:
        store = ScanStore(url)
    except Exception as error:
        pytest.skip(f"database unreachable: {error}")
    scan_id = str(uuid.uuid4())
    finding = {
        "ruleId": "N_PLUS_ONE_IN_LOOP",
        "severity": "HIGH",
        "confidence": "MEDIUM",
        "file": "a.ts",
        "line": 3,
        "title": "t",
        "body": "b",
        "evidence": [
            {"source": "RUNTIME", "description": "d"},
            {"source": "SQL", "description": "q"},
        ],
        "fingerprint": "fp",
    }
    low = {**finding, "severity": "LOW", "line": 1, "fingerprint": "fp2"}
    try:
        store.start(scan_id, "test-app", ["static_orm"], {"commit": "x", "dirty": False})
        store.finish(
            scan_id,
            findings=[low, finding],
            layer_seconds={"static_orm": 0.1},
            load_session=None,
            query_analytics={"statements": 1},
            data_quality=[],
            schema_view={},
        )
        rows = store.findings(scan_id)
        assert [r["finding_id"] for r in rows] == ["F001", "F002"]
        assert rows[0]["severity"] == "HIGH", "most severe first"
        assert rows[0]["layers"] == ["RUNTIME", "SQL"]
        viewer = str(uuid.uuid4())
        summary = store.scans("test-app", viewer=viewer)[0]
        assert (summary["high"], summary["low"], summary["total"]) == (1, 1, 2)
        assert store.latest_scan_id("test-app", viewer=viewer) == scan_id
    finally:
        store.conn.execute("DELETE FROM dashboard.scan WHERE scan_id = %s", (scan_id,))
        store.close()

"""Approach D wired into the live dashboard: the `/v1/scans/{scan_id}/ai-scan` route (admin-only,
opt-in, never automatic) and `ScanStore.add_findings()` (appending to an already-finished scan)."""

import copy
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from api.dashboard import app as dashboard
from api.dashboard.store import ScanStore
from tests.api.auth_fakes import make, sign_in
from tests.api.test_dashboard_api import SCAN, FakeStore


class FakeStoreWithAiScan(FakeStore):
    def __init__(self):
        super().__init__()
        self.added: list[tuple] = []

    def add_findings(self, scan_id, findings, ai_scan):
        self.added.append((scan_id, findings, ai_scan))
        self.scan_row["ai_scan"] = ai_scan
        self.scan_row["ai_scan_status"] = None
        self.scan_row["ai_scan_error"] = None
        return len(findings)

    def start_ai_scan(self, scan_id, total):
        self.scan_row["ai_scan_status"] = "running"
        self.scan_row["ai_scan_total"] = total
        self.scan_row["ai_scan_done"] = 0
        self.scan_row["ai_scan_error"] = None

    def bump_ai_scan_progress(self, scan_id):
        self.scan_row["ai_scan_done"] = (self.scan_row.get("ai_scan_done") or 0) + 1

    def fail_ai_scan(self, scan_id, error):
        self.scan_row["ai_scan_status"] = "failed"
        self.scan_row["ai_scan_error"] = error


def _wait_for_background_ai_scan(client, timeout=2.0):
    """The route returns as soon as the call sites to judge are known; the (fake, near-instant)
    judging itself finishes a moment later on a background thread. Polling the lock is the signal
    available from outside: it is held for exactly as long as that thread is still running."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if dashboard._scan_lock.acquire(blocking=False):
            dashboard._scan_lock.release()
            return
        time.sleep(0.02)
    raise AssertionError("the background AI scan never released the scan lock")


@pytest.fixture
def client():
    """The *first* account verified is always admin (auth/service.py) — this is that account."""
    service, _, mail, _ = make()
    dashboard.app.state.store = FakeStoreWithAiScan()
    dashboard.app.state.auth = service
    dashboard.app.state.__dict__.pop("explainer", None)
    with TestClient(dashboard.app, headers=sign_in(service, mail, "admin@example.com")) as c:
        yield c


@pytest.fixture
def non_admin_client():
    service, _, mail, _ = make()
    dashboard.app.state.store = FakeStoreWithAiScan()
    dashboard.app.state.auth = service
    dashboard.app.state.__dict__.pop("explainer", None)
    sign_in(service, mail, "admin@example.com")  # first account: takes the admin slot
    headers = sign_in(service, mail, "second@example.com")  # second: an ordinary user
    with TestClient(dashboard.app, headers=headers) as c:
        yield c


def test_a_non_admin_cannot_trigger_an_ai_scan(non_admin_client):
    response = non_admin_client.post(f"/v1/scans/{SCAN}/ai-scan", json={})
    assert response.status_code == 403
    assert "administrators" in response.json()["detail"]


def test_an_unknown_provider_is_rejected_before_anything_runs(client):
    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "made-up-llm"})
    assert response.status_code == 422
    assert "made-up-llm" in response.json()["detail"]
    assert client.app.state.store.added == []


_ALL_KEYS = (
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
)


def test_ai_providers_lists_only_those_with_a_key_and_never_the_key(client, monkeypatch):
    for key in _ALL_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret-deepseek")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-secret-groq")
    monkeypatch.setattr(dashboard, "_local_server_up", lambda base_url: False)
    response = client.get("/v1/ai-providers")
    assert response.status_code == 200
    body = response.json()
    assert [p["name"] for p in body] == ["deepseek", "groq"]
    assert {p["name"]: p["free"] for p in body} == {"deepseek": False, "groq": True}
    assert "secret" not in response.text


def test_ai_providers_includes_local_ollama_only_while_it_answers(client, monkeypatch):
    for key in _ALL_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(dashboard, "_local_server_up", lambda base_url: True)
    body = client.get("/v1/ai-providers").json()
    assert [(p["name"], p["local"], p["free"]) for p in body] == [("ollama", True, True)]
    monkeypatch.setattr(dashboard, "_local_server_up", lambda base_url: False)
    assert client.get("/v1/ai-providers").json() == []


def test_a_free_openai_compatible_provider_is_accepted_by_the_ai_scan_route(client, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "groq"})
    # Accepted as a provider name (not 422); rejected only for the missing key.
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize(
    ("owner_id", "expected_key"),
    [("d73e85aa-437d-4430-97c1-1aa9ad3f8a0d", "d73e85aa"), (None, "shared")],
)
def test_ai_scan_reuses_the_clone_in_its_owners_folder(monkeypatch, tmp_path, owner_id, expected_key):
    from api.dashboard import aiscan

    seen = {}

    class Resolved:
        root = tmp_path
        schema_path = None

    def fake_resolve(**kwargs):
        seen.update(kwargs)
        return Resolved()

    monkeypatch.setattr(aiscan.projects, "resolve", fake_resolve)
    scan = {
        "kind": "project",
        "app": "someproject",
        "owner_id": owner_id,
        "source": {"kind": "git", "origin": "https://github.com/example/private-repo"},
    }
    aiscan._resolve_source(scan)
    assert seen["owner_key"] == expected_key
    assert seen["refresh"] is False


def test_a_failure_before_the_ai_scan_starts_reports_the_real_cause(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")

    def failing_run(*args, **kwargs):
        raise RuntimeError("could not clone https://github.com/example/private-repo")

    monkeypatch.setattr(dashboard, "run_ai_scan", failing_run)
    monkeypatch.setattr("api.dashboard.app._ai_cache", lambda request: object())
    started = time.monotonic()
    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "groq"})
    assert response.status_code == 502
    assert "could not clone" in response.json()["detail"]
    assert time.monotonic() - started < 5  # not the 10-second "did not start in time" wait
    _wait_for_background_ai_scan(client)


def test_active_scan_is_idle_when_nothing_runs(client):
    assert client.get("/v1/scans/active").json() == {"running": False}


def test_active_scan_shows_the_owner_what_is_running(client, monkeypatch):
    me = client.get("/v1/auth/me").json()["id"]
    assert dashboard._scan_lock.acquire(blocking=False)
    try:
        monkeypatch.setattr(
            dashboard,
            "_active_job",
            {"scan_id": SCAN, "app": "someproject", "kind": "ai", "owner_id": me},
        )
        assert client.get("/v1/scans/active").json() == {
            "running": True,
            "mine": True,
            "scan_id": SCAN,
            "app": "someproject",
            "kind": "ai",
        }
    finally:
        dashboard._scan_lock.release()


def test_active_scan_hides_another_users_project(non_admin_client, monkeypatch):
    assert dashboard._scan_lock.acquire(blocking=False)
    try:
        monkeypatch.setattr(
            dashboard,
            "_active_job",
            {"scan_id": SCAN, "app": "private-project", "kind": "scan", "owner_id": "someone-else"},
        )
        response = non_admin_client.get("/v1/scans/active")
        assert response.json() == {"running": True, "mine": False}
        assert "private-project" not in response.text
    finally:
        dashboard._scan_lock.release()


def test_the_active_job_is_cleared_when_the_background_work_ends():
    lock = __import__("threading").Lock()
    lock.acquire()
    dashboard._run_in_background(lambda: None, lock, {"scan_id": SCAN, "app": "x", "kind": "scan", "owner_id": "u"})
    deadline = time.monotonic() + 2
    while lock.locked() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not lock.locked()
    assert dashboard._active_job is None


def test_someone_elses_scan_is_a_404_not_a_403(client):
    response = client.post("/v1/scans/00000000-0000-0000-0000-000000000000/ai-scan", json={})
    assert response.status_code == 404


def test_a_successful_run_appends_findings_and_returns_the_summary(client, monkeypatch):
    class FakeResult:
        def __init__(self, finding):
            self.finding = finding

    class FakeWindow:
        file = "a.ts"

    class FakeFinding:
        def model_dump(self, **kw):
            return {"ruleId": "N_PLUS_ONE_IN_LOOP", "detector": "llm", "fingerprint": "llm:abc"}

    def fake_find_call_sites(root, schema_text="", max_windows=50):
        return [FakeWindow()]

    def fake_run_cached(discoverer, verifier, window, cache):
        return FakeResult(FakeFinding())

    class FakeProvider:
        name = "fake-model"

        def __init__(self):
            from analyzers.llm.provider import Usage

            self.usage = Usage(calls=1, input_tokens=10, output_tokens=5)

        def complete(self, system, user):
            return ""

    monkeypatch.setattr("api.dashboard.aiscan.find_call_sites", fake_find_call_sites)
    monkeypatch.setattr("api.dashboard.aiscan.run_cached", fake_run_cached)
    monkeypatch.setattr("api.dashboard.aiscan.build_provider", lambda name: FakeProvider())
    monkeypatch.setattr("api.dashboard.app.build_provider", lambda name: FakeProvider())
    monkeypatch.setattr(
        "api.dashboard.aiscan._resolve_source", lambda scan: (__import__("pathlib").Path("."), "")
    )
    monkeypatch.setattr("api.dashboard.app._ai_cache", lambda request: object())

    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "anthropic"})
    assert response.status_code == 201
    assert response.json() == {"scan_id": SCAN, "status": "running"}
    _wait_for_background_ai_scan(client)

    [(scan_id, findings, ai_scan)] = client.app.state.store.added
    assert scan_id == SCAN
    assert findings == [
        {"ruleId": "N_PLUS_ONE_IN_LOOP", "detector": "llm", "fingerprint": "llm:abc"}
    ]
    assert ai_scan["windowsScanned"] == 1
    assert ai_scan["findingsAdded"] == 1
    assert ai_scan["provider"] == "anthropic"
    assert ai_scan["usage"]["calls"] == 2  # discoverer + verifier, one each
    assert client.app.state.store.scan_row["ai_scan_status"] is None  # cleared on success


def test_a_missing_api_key_is_a_clear_503_not_a_crash(client, monkeypatch):
    def raise_not_configured(name):
        raise RuntimeError(f"{name} needs an API key")

    monkeypatch.setattr("api.dashboard.app.build_provider", raise_not_configured)
    monkeypatch.setattr("api.dashboard.app._ai_cache", lambda request: object())

    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "deepseek"})
    assert response.status_code == 503
    assert "API key" in response.json()["detail"]
    # rejected before anything was even spawned in the background
    assert client.app.state.store.added == []


def test_the_scan_lock_is_released_even_when_the_background_ai_scan_fails(client, monkeypatch):
    """A failure after the response has already gone out (e.g. a provider error mid-judging)
    has no HTTP response left to attach it to — it is recorded on the scan row instead, and the
    lock is still released so the next scan isn't stuck behind a dead one."""
    monkeypatch.setattr("api.dashboard.app.build_provider", lambda name: object())
    monkeypatch.setattr(
        "api.dashboard.aiscan._resolve_source", lambda scan: (__import__("pathlib").Path("."), "")
    )
    monkeypatch.setattr(
        "api.dashboard.aiscan.find_call_sites",
        lambda root, schema_text="", max_windows=50: [object()],
    )
    monkeypatch.setattr("api.dashboard.aiscan.build_provider", lambda name: object())

    def boom(discoverer, verifier, window, cache):
        raise RuntimeError("boom")

    monkeypatch.setattr("api.dashboard.aiscan.run_cached", boom)
    monkeypatch.setattr("api.dashboard.app._ai_cache", lambda request: object())

    response = client.post(f"/v1/scans/{SCAN}/ai-scan", json={"provider": "anthropic"})
    assert response.status_code == 201  # it had already started by the time it failed
    _wait_for_background_ai_scan(client)

    assert client.app.state.store.scan_row["ai_scan_status"] == "failed"
    assert "boom" in client.app.state.store.scan_row["ai_scan_error"]


# ---- the real store (needs the results database) -----------------------------------------------


def test_add_findings_appends_without_touching_what_finish_already_wrote():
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
    static_finding = {
        "ruleId": "N_PLUS_ONE_IN_LOOP",
        "severity": "HIGH",
        "confidence": "HIGH",
        "file": "a.ts",
        "line": 3,
        "title": "t",
        "body": "b",
        "evidence": [{"source": "STATIC_SOURCE", "description": "d"}],
        "fingerprint": "fp-static",
    }
    try:
        store.start(scan_id, "test-app", ["static_orm"], {"commit": "x", "dirty": False})
        store.finish(
            scan_id,
            findings=[static_finding],
            layer_seconds={"static_orm": 0.1},
            load_session=None,
            query_analytics={},
            data_quality=[],
            schema_view={},
        )
        before = copy.deepcopy(store.findings(scan_id))

        llm_finding = {
            "ruleId": "MISSING_PAGINATION",
            "severity": "MEDIUM",
            "confidence": "HIGH",
            "file": "b.ts",
            "line": 7,
            "title": "t2",
            "body": "b2",
            "evidence": [{"source": "STATIC_SOURCE", "description": "d2"}],
            "fingerprint": "llm:fp-2",
            "detector": "llm",
        }
        added = store.add_findings(
            scan_id, [llm_finding], ai_scan={"provider": "deepseek", "findingsAdded": 1}
        )
        assert added == 1

        after = store.findings(scan_id)
        assert after[0] == before[0], "the static finding is untouched"
        assert [r["finding_id"] for r in after] == ["F001", "F002"]
        new_row = next(r for r in after if r["finding_id"] == "F002")
        assert new_row["detector"] == "llm"
        assert before[0]["detector"] is None, "a static finding's detector column is NULL"

    finally:
        store.conn.execute("DELETE FROM dashboard.scan WHERE scan_id = %s", (scan_id,))
        store.close()


def test_add_findings_with_an_empty_list_is_a_no_op():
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
    try:
        store.start(scan_id, "test-app", ["static_orm"], {"commit": "x", "dirty": False})
        store.finish(
            scan_id,
            findings=[],
            layer_seconds={},
            load_session=None,
            query_analytics={},
            data_quality=[],
            schema_view={},
        )
        assert (
            store.add_findings(scan_id, [], ai_scan={"findingsAdded": 0, "windowsScanned": 23}) == 0
        )
        assert store.findings(scan_id) == []
        # The audit trail (DESIGN.md) must still be recorded: a real AI scan that confirmed
        # nothing is not indistinguishable from one that never ran.
        scan = store.scan(scan_id, viewer=str(uuid.uuid4()))
        assert scan["ai_scan"] == {"findingsAdded": 0, "windowsScanned": 23}
    finally:
        store.conn.execute("DELETE FROM dashboard.scan WHERE scan_id = %s", (scan_id,))
        store.close()


def test_postgres_result_cache_round_trips_and_survives_a_fresh_connection():
    url = os.environ.get("DBINSIGHT_TEST_DATABASE_URL") or os.environ.get(
        "DBINSIGHT_RESULTS_DATABASE_URL"
    )
    if not url:
        pytest.skip("no database configured")
    from analyzers.llm.cache import cache_key
    from analyzers.llm.contract import Candidate, Verdict
    from api.dashboard.aicache import PostgresResultCache

    key = cache_key("discoverer", "test-model", f"unique message {uuid.uuid4()}")
    candidate = Candidate(matches=True, rule_id="N_PLUS_ONE_IN_LOOP", reasoning="r", cited_span="c")
    try:
        cache = PostgresResultCache(url)
    except Exception as error:
        pytest.skip(f"database unreachable: {error}")
    try:
        assert cache.get_candidate(key) is None
        assert cache.misses == 1 and cache.hits == 0

        cache.put_candidate(key, candidate)
        assert cache.get_candidate(key) == candidate
        assert cache.hits == 1

        # A fresh connection (the next request, or after a restart) must still see it.
        reconnected = PostgresResultCache(url)
        assert reconnected.get_candidate(key) == candidate

        verdict = Verdict(confirmed=True, downgrade=False, reasoning="r")
        v_key = cache_key("verifier", "test-model", f"unique verifier message {uuid.uuid4()}")
        assert cache.get_verdict(v_key) is None
        cache.put_verdict(v_key, verdict)
        assert cache.get_verdict(v_key) == verdict
    finally:
        cache.conn.execute("DELETE FROM ai_scan.cache WHERE cache_key = %s", (key,))
        cache.close()


def test_run_ai_scan_hits_the_cache_on_a_second_call_and_calls_the_provider_zero_times():
    url = os.environ.get("DBINSIGHT_TEST_DATABASE_URL") or os.environ.get(
        "DBINSIGHT_RESULTS_DATABASE_URL"
    )
    if not url:
        pytest.skip("no database configured")
    import json as jsonlib

    from analyzers.llm.window import CodeWindow
    from api.dashboard import aiscan
    from api.dashboard.aicache import PostgresResultCache

    try:
        store = ScanStore(url)
        cache = PostgresResultCache(url)
    except Exception as error:
        pytest.skip(f"database unreachable: {error}")

    scan_id = str(uuid.uuid4())
    window = CodeWindow(
        file="a.ts",
        start_line=1,
        end_line=1,
        enclosing_function=f"f_{uuid.uuid4().hex[:8]}",  # unique: isolates this test's cache keys
        call_text="await db.thing.findFirst()",
        window_text="for (const x of xs) { await db.thing.findFirst(); }",
    )
    match = jsonlib.dumps(
        {"matches": True, "rule_id": "N_PLUS_ONE_IN_LOOP", "reasoning": "r", "cited_span": "c"}
    )
    confirm = jsonlib.dumps({"confirmed": True, "downgrade": False, "reasoning": "r"})

    class ScriptedProvider:
        def __init__(self, reply):
            from analyzers.llm.provider import Usage

            self.name = "test-model"
            self._reply = reply
            self.calls = 0
            self.usage = Usage()

        def complete(self, system, user):
            self.calls += 1
            self.usage += type(self.usage)(calls=1)
            return self._reply

    created: list = []

    def fake_build_provider(name):
        # Each run_ai_scan call asks for a discoverer then a verifier: even calls answer the
        # Discoverer's question, odd calls answer the Verifier's.
        provider = ScriptedProvider(match if len(created) % 2 == 0 else confirm)
        created.append(provider)
        return provider

    original_find_call_sites = aiscan.find_call_sites
    original_build_provider = aiscan.build_provider
    original_resolve_source = aiscan._resolve_source
    aiscan.find_call_sites = lambda root, schema_text="", max_windows=50: [window]
    aiscan.build_provider = fake_build_provider
    aiscan._resolve_source = lambda scan: (__import__("pathlib").Path("."), "")
    try:
        store.start(scan_id, "test-app", ["static_orm"], {"commit": "x", "dirty": False})
        store.finish(
            scan_id,
            findings=[],
            layer_seconds={},
            load_session=None,
            query_analytics={},
            data_quality=[],
            schema_view={},
        )
        scan_row = store.scan(scan_id, viewer=str(uuid.uuid4()))

        first = aiscan.run_ai_scan(scan_row, store, "anthropic", cache)
        assert first["findingsAdded"] == 1
        discoverer_1, verifier_1 = created[0], created[1]
        assert discoverer_1.calls == 1 and verifier_1.calls == 1

        second = aiscan.run_ai_scan(scan_row, store, "anthropic", cache)
        assert second["findingsAdded"] == 1
        discoverer_2, verifier_2 = created[2], created[3]
        assert (discoverer_2.calls, verifier_2.calls) == (0, 0), (
            "a cache hit must not call the provider"
        )
        assert second["cache"]["hits"] == 2  # the candidate, then the verdict
    finally:
        aiscan.find_call_sites = original_find_call_sites
        aiscan.build_provider = original_build_provider
        aiscan._resolve_source = original_resolve_source
        from analyzers.llm.cache import cache_key as _key
        from analyzers.llm.contract import Candidate as _Candidate
        from analyzers.llm.prompt import discoverer_user, verifier_user

        reconstructed_candidate = _Candidate(
            matches=True, rule_id="N_PLUS_ONE_IN_LOOP", reasoning="r", cited_span="c"
        )
        d_key = _key("discoverer", "test-model", discoverer_user(window))
        v_key = _key("verifier", "test-model", verifier_user(window, reconstructed_candidate))
        cache.conn.execute("DELETE FROM ai_scan.cache WHERE cache_key IN (%s, %s)", (d_key, v_key))
        store.conn.execute("DELETE FROM dashboard.scan WHERE scan_id = %s", (scan_id,))
        store.close()
        cache.close()

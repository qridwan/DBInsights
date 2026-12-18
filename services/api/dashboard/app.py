"""Dashboard API.

    uv run uvicorn api.dashboard.app:app --port 8710

Every route except /health and /v1/auth/* needs a signed-in user (`Authorization: Bearer <token>`).
Data is isolated by owner: a scanned project belongs to whoever scanned it and is invisible to
everyone else (a request for someone else's scan is a 404, never a 403, so its existence is not
revealed). The built-in test apps are open to every signed-in user. Nothing here changes a
finding's type, severity or confidence: findings are served exactly as stored.
"""

import os
import shutil
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict

from analyzers.finding import Finding
from analyzers.llm.provider import OPENAI_COMPATIBLE_PRESETS, build_provider, provider_catalog
from analyzers.llm.provider import PROVIDER_NAMES as AI_SCAN_PROVIDERS
from api.explain import AnthropicLLM, DeepSeekLLM, Explainer, ExplainError, PostgresCache
from experiments.ablation.experiment import REPO_ROOT

from . import fsbrowse
from . import project as projects
from .aicache import PostgresResultCache
from .aiscan import run_ai_scan
from .auth.mailer import mailer_from_env
from .auth.routes import CurrentUser, admin_emails, auth_error_response
from .auth.routes import router as auth_router
from .auth.service import AuthError, AuthService
from .auth.store import AuthStore
from .scan import run_project_scan, run_scan
from .store import ScanStore

APPS = sorted(
    p.name for p in (REPO_ROOT / "apps").iterdir() if (p / "prisma" / "schema.prisma").exists()
)
_scan_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = os.environ.get("DBINSIGHT_RESULTS_DATABASE_URL")
    if not hasattr(app.state, "store"):
        app.state.store = ScanStore(url or os.environ["DBINSIGHT_RESULTS_DATABASE_URL"])
    if not hasattr(app.state, "auth"):
        app.state.auth = AuthService(
            AuthStore(url or os.environ["DBINSIGHT_RESULTS_DATABASE_URL"]),
            mailer_from_env(),
            admin_emails=admin_emails(),
        )
    yield


app = FastAPI(title="DBInsight dashboard API", lifespan=lifespan)
app.add_exception_handler(AuthError, auth_error_response)  # type: ignore[arg-type]
app.include_router(auth_router)


def get_store(request: Request) -> ScanStore:
    return request.app.state.store


StoreDep = Annotated[ScanStore, Depends(get_store)]


def _known(store: ScanStore, user: dict[str, Any]) -> set[str]:
    return set(APPS) | {p["app"] for p in store.projects(user["id"])}


def _require_app(name: str, store: ScanStore, user: dict[str, Any]) -> str:
    if name not in _known(store, user):
        raise HTTPException(404, f"unknown app or project '{name}'")
    return name


def _scan_or_404(store: ScanStore, scan_id: str, user: dict[str, Any]) -> dict[str, Any]:
    """The scan if this user may see it. Someone else's scan is indistinguishable from none."""
    try:
        scan = store.scan(scan_id, viewer=user["id"])
    except Exception as error:  # a malformed uuid
        raise HTTPException(404, "no such scan") from error
    if scan is None:
        raise HTTPException(404, "no such scan")
    return scan


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/apps")
def apps(store: StoreDep, user: CurrentUser) -> list[dict[str, Any]]:
    """The built-in test apps, then this user's scanned projects."""
    out = []
    for name in APPS:
        scans = store.scans(name, limit=1, viewer=user["id"])
        out.append(
            {"app": name, "kind": "app", "source": None, "latest_scan": scans[0] if scans else None}
        )
    for project in store.projects(user["id"]):
        scans = store.scans(project["app"], limit=1, viewer=user["id"])
        out.append(
            {
                "app": project["app"],
                "kind": "project",
                "source": project["source"],
                "latest_scan": scans[0] if scans else None,
            }
        )
    return out


@app.get("/v1/apps/{app_name}/scans")
def scans(
    app_name: str,
    store: StoreDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return store.scans(_require_app(app_name, store, user), limit, viewer=user["id"])


#: The job holding `_scan_lock`, so the dashboard can show "already scanning" instead of a 409.
#: Set and cleared only while the lock is held, by _run_in_background below.
_active_job: dict[str, Any] | None = None


def _run_in_background(
    target: Any, lock: threading.Lock, job: dict[str, Any] | None = None
) -> None:
    """Runs `target()` (a closure over run_scan/run_project_scan) on its own thread and releases
    `lock` once it finishes. Any failure is already recorded on the scan row (run_scan/
    run_project_scan call store.fail() themselves) — there is no HTTP response left to attach it
    to by the time this runs, so it is only logged, not re-raised.

    `job` ({scan_id, app, kind, owner_id}) is published as the active job until it finishes."""
    global _active_job
    _active_job = job

    def worker() -> None:
        global _active_job
        try:
            target()
        except Exception as error:  # noqa: BLE001 - already persisted via store.fail(); just log it
            print(f"background scan failed: {type(error).__name__}: {error}")
        finally:
            _active_job = None
            lock.release()

    threading.Thread(target=worker, daemon=True).start()


@app.get("/v1/scans/active")
def active_scan(user: CurrentUser) -> dict[str, Any]:
    """Whether a scan (regular or AI) is running right now. Only one runs at a time, for everyone.
    Its details are returned only to its owner; anyone else learns just that one is running, so
    another user's private project is never revealed."""
    job = _active_job
    if not _scan_lock.locked():
        return {"running": False}
    if job is None or job.get("owner_id") != user["id"]:
        return {"running": True, "mine": False}
    return {
        "running": True,
        "mine": True,
        "scan_id": job["scan_id"],
        "app": job["app"],
        "kind": job["kind"],
    }


@app.post("/v1/apps/{app_name}/scans", status_code=201)
def start_scan(app_name: str, store: StoreDep, user: CurrentUser) -> dict[str, Any]:
    if app_name not in APPS:
        raise HTTPException(
            404, f"'{app_name}' is not a built-in app; scan a project with POST /v1/projects/scans"
        )
    if not _scan_lock.acquire(blocking=False):
        raise HTTPException(409, "a scan is already running")
    scan_id = str(uuid.uuid4())
    ready = threading.Event()
    _run_in_background(
        lambda: run_scan(app_name, store, user["id"], scan_id=scan_id, ready=ready),
        _scan_lock,
        {"scan_id": scan_id, "app": app_name, "kind": "scan", "owner_id": user["id"]},
    )
    if not ready.wait(timeout=10):
        raise HTTPException(500, "scan did not start in time")
    return {"scan_id": scan_id}


class ProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str | None = None
    git_url: str | None = None
    schema_path: str | None = None
    name: str | None = None


def _scan_project(
    store: ScanStore, user: dict[str, Any], *, refresh: bool = False, **request: str | None
) -> dict[str, Any]:
    try:
        source = projects.resolve(
            refresh=refresh,
            owner_key=user["id"][:8],
            allow_local=user["can_scan_local"],
            **request,
        )
    except projects.ProjectError as error:
        raise HTTPException(error.status, str(error)) from error
    except Exception as error:  # a git failure or timeout
        raise HTTPException(502, f"could not fetch the project: {error}") from error
    if source.name in APPS:
        raise HTTPException(409, f"'{source.name}' is a built-in app; choose another project name")
    if not _scan_lock.acquire(blocking=False):
        raise HTTPException(409, "a scan is already running")
    scan_id = str(uuid.uuid4())
    ready = threading.Event()
    _run_in_background(
        lambda: run_project_scan(source, store, user["id"], scan_id=scan_id, ready=ready),
        _scan_lock,
        {"scan_id": scan_id, "app": source.name, "kind": "scan", "owner_id": user["id"]},
    )
    if not ready.wait(timeout=10):
        raise HTTPException(500, "scan did not start in time")
    return {"scan_id": scan_id, "app": source.name}


@app.post("/v1/projects/scans", status_code=201)
def scan_project(body: ProjectRequest, store: StoreDep, user: CurrentUser) -> dict[str, Any]:
    """Scan a project given as a local path (administrators) or an https Git URL. Approach B: no
    database. The project is private to the user who scanned it."""
    return _scan_project(
        store,
        user,
        path=body.path,
        git_url=body.git_url,
        schema_path=body.schema_path,
        name=body.name,
    )


@app.post("/v1/projects/{name}/rescan", status_code=201)
def rescan_project(name: str, store: StoreDep, user: CurrentUser) -> dict[str, Any]:
    """Scan one of your projects again from its stored source (a Git project is updated first)."""
    known = next((p for p in store.projects(user["id"]) if p["app"] == name), None)
    if known is None:
        raise HTTPException(404, f"no scanned project '{name}'")
    source = known["source"] or {}
    is_git = source.get("kind") == "git"
    return _scan_project(
        store,
        user,
        refresh=True,
        path=None if is_git else source.get("origin"),
        git_url=source.get("origin") if is_git else None,
        schema_path=source.get("schema_path"),
        name=name,
    )


@app.get("/v1/fs/browse")
def browse_folders(
    user: CurrentUser, path: str | None = None, hidden: bool = False
) -> dict[str, Any]:
    """Directories inside a folder on this machine, for choosing a project to scan. Administrators
    only: the same people who may scan a server folder."""
    if not user["can_scan_local"]:
        raise HTTPException(403, "browsing folders on the server is limited to administrators")
    try:
        return fsbrowse.browse(path, hidden)
    except fsbrowse.BrowseError as error:
        raise HTTPException(error.status, str(error)) from error


@app.delete("/v1/projects/{name}", status_code=204)
def delete_project(name: str, store: StoreDep, user: CurrentUser) -> Response:
    """Remove one of your projects: its scans, findings, and the cloned copy."""
    if store.delete_project(user["id"], name) == 0:
        raise HTTPException(404, f"no scanned project '{name}'")
    shutil.rmtree(projects.WORK / user["id"][:8] / name, ignore_errors=True)
    return Response(status_code=204)


@app.get("/v1/scans/{scan_id}")
def scan_summary(scan_id: str, store: StoreDep, user: CurrentUser) -> dict[str, Any]:
    scan = _scan_or_404(store, scan_id, user)
    counts = next(
        (s for s in store.scans(scan["app"], viewer=user["id"]) if str(s["scan_id"]) == scan_id), {}
    )
    return {
        **{k: scan[k] for k in ("scan_id", "app", "started_at", "finished_at", "status", "error")},
        "layers": scan["layers"],
        "layer_seconds": scan["layer_seconds"],
        # Live while the scan runs in the background: layers finished so far, in order, so a
        # polling client can show real step-by-step progress instead of a blind spinner.
        "progress": scan["progress"],
        "ai_scan": scan["ai_scan"],
        "ai_scan_status": scan["ai_scan_status"],
        "ai_scan_progress": (
            {"total": scan["ai_scan_total"], "done": scan["ai_scan_done"]}
            if scan["ai_scan_total"] is not None
            else None
        ),
        "ai_scan_error": scan["ai_scan_error"],
        "git_commit": scan["git_commit"],
        "git_dirty": scan["git_dirty"],
        "kind": scan["kind"],
        "source": scan["source"],
        "counts": {k: counts.get(k, 0) for k in ("high", "medium", "low", "total")},
    }


@app.get("/v1/scans/{scan_id}/findings")
def findings(
    scan_id: str,
    store: StoreDep,
    user: CurrentUser,
    severity: str | None = None,
    confidence: str | None = None,
    rule: str | None = None,
    layer: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    _scan_or_404(store, scan_id, user)
    rows = store.findings(scan_id)
    return [
        r
        for r in rows
        if (severity is None or r["severity"] == severity.upper())
        and (confidence is None or r["confidence"] == confidence.upper())
        and (rule is None or r["rule_id"] == rule)
        and (layer is None or layer.upper() in r["layers"])
        and (status is None or r["status"] == status)
    ]


@app.get("/v1/scans/{scan_id}/findings/{finding_id}")
def finding(scan_id: str, finding_id: str, store: StoreDep, user: CurrentUser) -> dict[str, Any]:
    _scan_or_404(store, scan_id, user)
    row = store.finding(scan_id, finding_id)
    if row is None:
        raise HTTPException(404, "no such finding")
    return row


class FindingStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "in_progress", "resolved", "wont_fix"]
    note: str | None = None


@app.patch("/v1/scans/{scan_id}/findings/{finding_id}/status")
def set_finding_status(
    scan_id: str, finding_id: str, body: FindingStatusRequest, store: StoreDep, user: CurrentUser
) -> dict[str, Any]:
    """Triage state for this finding's `fingerprint`, shared by every scan of this project: any
    signed-in viewer of the scan may set it, not just administrators — this is day-to-day dev
    workflow, not a privileged or costed action like the AI scan below."""
    scan = _scan_or_404(store, scan_id, user)
    row = store.finding(scan_id, finding_id)
    if row is None:
        raise HTTPException(404, "no such finding")
    return store.set_finding_status(
        scan["app"], row["fingerprint"], body.status, body.note, user["id"]
    )


def _explainer(request: Request) -> Explainer:
    """Picks whichever provider actually has a key configured — Anthropic first if both are
    set, matching the AI-scan route's default. Never silently falls back to the other key
    behind the one that was deliberately set; absent both, a clear 503 names what to set."""
    if not hasattr(request.app.state, "explainer"):
        if os.environ.get("ANTHROPIC_API_KEY"):
            llm = AnthropicLLM()
        elif os.environ.get("DEEPSEEK_API_KEY"):
            llm = DeepSeekLLM()
        else:
            raise HTTPException(
                503,
                "the explanation layer is not configured "
                "(set ANTHROPIC_API_KEY or DEEPSEEK_API_KEY)",
            )
        request.app.state.explainer = Explainer(
            llm, PostgresCache(os.environ["DBINSIGHT_RESULTS_DATABASE_URL"])
        )
    return request.app.state.explainer


def _load_finding_for_explanation(
    store: ScanStore, scan_id: str, finding_id: str, user: dict[str, Any]
) -> Finding:
    _scan_or_404(store, scan_id, user)
    row = store.finding(scan_id, finding_id)
    if row is None:
        raise HTTPException(404, "no such finding")
    return Finding.model_validate(
        {
            "schemaVersion": 1,
            "ruleId": row["rule_id"],
            "severity": row["severity"],
            "confidence": row["confidence"],
            "file": row["file"],
            "line": row["line"],
            "endLine": row["end_line"],
            "title": row["title"],
            "body": row["body"],
            "evidence": row["evidence"],
            "suggestedFix": row["suggested_fix"],
            "fingerprint": row["fingerprint"],
        }
    )


@app.get("/v1/scans/{scan_id}/findings/{finding_id}/explanation/cached")
def cached_explanation(
    scan_id: str, finding_id: str, request: Request, store: StoreDep, user: CurrentUser
):
    """The already-saved explanation for this finding, or 404 — never calls the model.

    The point: an explanation generated once (for this finding, or any other whose evidence is
    identical) is saved and visible to every later viewer automatically, not re-gated behind
    another click and another model call each time someone opens the finding.
    """
    stored = _load_finding_for_explanation(store, scan_id, finding_id, user)
    found = _explainer(request).peek(stored)
    if found is None:
        raise HTTPException(404, "not yet explained")
    return found.model_dump()


@app.get("/v1/scans/{scan_id}/findings/{finding_id}/explanation")
def explanation(
    scan_id: str, finding_id: str, request: Request, store: StoreDep, user: CurrentUser
):
    """Downstream text only: the finding is read, projected, and never modified."""
    stored = _load_finding_for_explanation(store, scan_id, finding_id, user)
    try:
        return _explainer(request).explain(stored).model_dump()
    except ExplainError as error:
        raise HTTPException(502, str(error)) from error


def _local_server_up(base_url: str, timeout: float = 1.0) -> bool:
    """A keyless local server (Ollama) counts as available only if it answers right now."""
    import urllib.request

    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/models", timeout=timeout) as reply:
            return reply.status == 200
    except Exception:
        return False


@app.get("/v1/ai-providers")
def ai_providers(user: CurrentUser) -> list[dict[str, Any]]:
    """The providers "Run AI scan" can use right now: a key is configured, or (for a local
    server) it is reachable. Keys themselves are never returned, only whether one is set."""
    available = []
    for info in provider_catalog():
        if not info.has_key:
            continue
        if info.local and not _local_server_up(OPENAI_COMPATIBLE_PRESETS[info.name].base_url):
            continue
        available.append(
            {
                "name": info.name,
                "label": info.label,
                "model": info.model,
                "free": info.free,
                "local": info.local,
            }
        )
    return available


class AiScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    #: One of AI_SCAN_PROVIDERS' keys ("anthropic", "deepseek", ...); validated against that
    #: dict rather than a fixed Literal, so a new Provider implementation only needs registering
    #: there (analyzers/llm/provider.py) to become choosable here too.
    provider: str = "anthropic"


def _ai_cache(request: Request) -> PostgresResultCache:
    """Lazily built once per process and kept on `app.state`, same pattern as `_explainer` — a
    cache hit must survive across separate "Run AI scan" clicks, not just within one call."""
    if not hasattr(request.app.state, "ai_cache"):
        request.app.state.ai_cache = PostgresResultCache(
            os.environ["DBINSIGHT_RESULTS_DATABASE_URL"]
        )
    return request.app.state.ai_cache


@app.post("/v1/scans/{scan_id}/ai-scan", status_code=201)
def ai_scan(
    scan_id: str, body: AiScanRequest, store: StoreDep, user: CurrentUser, request: Request
) -> dict[str, Any]:
    """Approach D (services/analyzers/llm), run once, on demand, against this scan's own source.

    Admin-only: distinct from `can_scan_local` (a filesystem-access risk) because this one has a
    real API cost attached to every click, not a security boundary. Never runs automatically.

    Runs on a background thread, the same way the regular scan does: the response comes back as
    soon as the call sites to judge are known (so GET /v1/scans/{id} has real progress to poll
    from the first request), not after every one of them has been sent to the model."""
    if user["role"] != "admin":
        raise HTTPException(403, "running an AI scan is limited to administrators")
    if body.provider not in AI_SCAN_PROVIDERS:
        raise HTTPException(
            422, f"unknown provider {body.provider!r}; choose one of {sorted(AI_SCAN_PROVIDERS)}"
        )
    scan = _scan_or_404(store, scan_id, user)
    try:
        build_provider(body.provider)  # fails fast (no network) if the key isn't configured
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    cache = _ai_cache(request)  # before taking the lock: a failure here must not leave it held
    if not _scan_lock.acquire(blocking=False):
        raise HTTPException(409, "a scan is already running")
    ready = threading.Event()
    startup_errors: list[Exception] = []

    def target() -> None:
        try:
            run_ai_scan(scan, store, body.provider, cache, ready=ready)
        except Exception as error:
            if not ready.is_set():
                # Failed before it started (e.g. the project's source could not be found or
                # cloned): wake the request now and report the real cause, not a timeout.
                startup_errors.append(error)
                ready.set()
            raise

    _run_in_background(
        target,
        _scan_lock,
        {"scan_id": scan_id, "app": scan["app"], "kind": "ai", "owner_id": user["id"]},
    )
    if not ready.wait(timeout=10):
        raise HTTPException(500, "AI scan did not start in time")
    if startup_errors:
        error = startup_errors[0]
        raise HTTPException(502, f"AI scan could not start: {error}")
    return {"scan_id": scan_id, "status": "running"}


def _snapshot(store: ScanStore, scan_id: str, column: str, user: dict[str, Any]) -> Any:
    return _scan_or_404(store, scan_id, user)[column]


@app.get("/v1/scans/{scan_id}/queries")
def queries(scan_id: str, store: StoreDep, user: CurrentUser) -> Any:
    return _snapshot(store, scan_id, "query_analytics", user)


@app.get("/v1/scans/{scan_id}/data-quality")
def data_quality(scan_id: str, store: StoreDep, user: CurrentUser) -> Any:
    return _snapshot(store, scan_id, "data_quality", user)


@app.get("/v1/scans/{scan_id}/schema")
def schema(scan_id: str, store: StoreDep, user: CurrentUser) -> Any:
    return _snapshot(store, scan_id, "schema_view", user)

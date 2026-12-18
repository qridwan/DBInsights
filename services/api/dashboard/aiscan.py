"""Approach D (services/analyzers/llm) wired into the live dashboard: an admin-triggered, opt-in
pass appended to an already-finished scan. Never runs automatically — it costs a real API call
per discovered window, so a user only pays for it by clicking the button.

Deliberately separate from scan.py's deterministic layers: this re-resolves the same source a
scan already used, but runs the two-stage Discoverer/Verifier pipeline instead of packages/core's
rules, and appends the result via ScanStore.add_findings() rather than scan.py's one-shot
finish() — the scan already finished; this is a second, independent pass over it.
"""

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from analyzers.llm.cache import ResultCache
from analyzers.llm.callsites import find_call_sites
from analyzers.llm.pipeline import run_cached
from analyzers.llm.provider import Provider, build_provider
from experiments.ablation.experiment import REPO_ROOT

from . import project as projects
from .store import ScanStore

#: Keeps a single click bounded in cost and time; the fixture corpus (M9.3) runs comfortably
#: under this.
MAX_WINDOWS = 50


def _resolve_source(scan: dict[str, Any]) -> tuple[Path, str]:
    """Returns (root, schema_text) for the scan's own source.

    A built-in app lives permanently under apps/ in the monorepo. A scanned project's clone
    persists on disk (project.py) until the project is deleted, so `refresh=False` here reuses
    it rather than re-cloning or re-fetching — this is a read-only second pass, not a rescan.
    """
    if scan["kind"] == "app":
        root = REPO_ROOT / "apps" / scan["app"]
        schema_file = root / "prisma" / "schema.prisma"
    else:
        source = scan["source"] or {}
        is_git = source.get("kind") == "git"
        # The clone lives under its owner's folder, the same key app.py's _scan_project used
        # when it cloned it; "shared" only for scans made before accounts existed. A wrong key
        # misses the existing clone and tries to clone again, which fails for private repos.
        owner_id = scan.get("owner_id")
        resolved = projects.resolve(
            refresh=False,
            owner_key=str(owner_id)[:8] if owner_id else "shared",
            allow_local=True,
            path=None if is_git else source.get("origin"),
            git_url=source.get("origin") if is_git else None,
            schema_path=source.get("schema_path"),
            name=scan["app"],
        )
        root = resolved.root
        schema_file = root / resolved.schema_path if resolved.schema_path else None
    schema_text = (
        schema_file.read_text(encoding="utf-8", errors="ignore")
        if schema_file and schema_file.is_file()
        else ""
    )
    return root, schema_text


def run_ai_scan(
    scan: dict[str, Any],
    store: ScanStore,
    provider_name: str,
    cache: ResultCache,
    max_windows: int = MAX_WINDOWS,
    ready: threading.Event | None = None,
) -> dict[str, Any]:
    """Runs Approach D against the scan's own source and appends confirmed findings to it.

    Uses `run_cached`, not `run`: a window already judged (by this provider, under this prompt
    version) in an earlier AI scan is never sent to the model again — the biggest cost lever
    available, since re-running on a mostly-unchanged project then costs close to nothing.

    Returns the `ai_scan` summary that was also recorded on the scan row. Zero findings is a
    valid, non-error result; a missing API key or unknown provider raises (the route turns that
    into the right HTTP status, the same way `_explainer` does for the existing explain layer).

    `ready`: set right after the total number of call sites is known and recorded — the one point
    before which a client polling for progress has nothing real to show yet (used by a caller that
    wants to respond to its HTTP request as soon as that happens, while judging continues on a
    background thread).
    """
    scan_id = scan["scan_id"]
    root, schema_text = _resolve_source(scan)
    windows = find_call_sites(root, schema_text=schema_text, max_windows=max_windows)
    store.start_ai_scan(scan_id, len(windows))
    if ready is not None:
        ready.set()

    try:
        discoverer: Provider = build_provider(provider_name)
        verifier: Provider = build_provider(provider_name)
        findings: list[dict[str, Any]] = []
        for window in windows:
            result = run_cached(discoverer, verifier, window, cache)
            if result.finding is not None:
                findings.append(
                    result.finding.model_dump(mode="json", by_alias=True, exclude_none=True)
                )
            store.bump_ai_scan_progress(scan_id)

        usage = discoverer.usage + verifier.usage
        cache_hits = getattr(cache, "hits", None)
        cache_misses = getattr(cache, "misses", None)
        ai_scan = {
            "provider": provider_name,
            "model": discoverer.name,
            "ranAt": datetime.now(UTC).isoformat(),
            "windowsScanned": len(windows),
            "findingsAdded": len(findings),
            "cache": {"hits": cache_hits, "misses": cache_misses},
            "usage": {
                "calls": usage.calls,
                "inputTokens": usage.input_tokens,
                "outputTokens": usage.output_tokens,
                "cacheReadTokens": usage.cache_read_tokens,
                "cacheWriteTokens": usage.cache_write_tokens,
            },
        }
    except Exception as error:
        store.fail_ai_scan(scan_id, f"{type(error).__name__}: {error}")
        raise
    store.add_findings(scan_id, findings, ai_scan)
    return ai_scan

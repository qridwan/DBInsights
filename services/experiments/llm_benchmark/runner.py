"""Runs the two-stage LLM pipeline over each test app and scores it against its manifest.

Kept free of argument parsing and provider construction so tests can drive it with a fake
`Provider` and never touch the network.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from analyzers.finding import Finding
from analyzers.llm.callsites import find_call_sites
from analyzers.llm.pipeline import run as run_window
from analyzers.llm.provider import Provider

from ..groundtruth.manifest import Manifest
from ..groundtruth.scorer import Counts, ScoreReport, score


@dataclass
class AppRun:
    app: str
    windows: int
    findings: list[Finding]
    report: ScoreReport
    failed_windows: int
    seconds: float
    errors: list[str] = field(default_factory=list)


def run_app(
    manifest: Manifest,
    repo_root: Path,
    discoverer: Provider,
    verifier: Provider,
    max_windows: int = 200,
    log: Callable[[str], None] = lambda _m: None,
) -> AppRun:
    source_dir = repo_root / (manifest.source_root or f"apps/{manifest.app}")
    schema_path = source_dir / "prisma" / "schema.prisma"
    schema_text = schema_path.read_text(encoding="utf-8") if schema_path.exists() else ""
    windows = find_call_sites(source_dir, schema_text, max_windows=max_windows)

    findings: list[Finding] = []
    errors: list[str] = []
    started = time.perf_counter()
    for index, window in enumerate(windows, 1):
        try:
            result = run_window(discoverer, verifier, window)
        except Exception as error:  # a provider/network failure must not abort the whole run
            errors.append(f"{window.file}:{window.start_line}: {type(error).__name__}: {error}")
            log(f"  [{index}/{len(windows)}] {window.file}:{window.start_line} FAILED ({error})")
            continue
        if result.finding is not None:
            findings.append(result.finding)
        log(
            f"  [{index}/{len(windows)}] {window.file}:{window.start_line} "
            f"-> {result.finding.rule_id if result.finding else 'no finding'}"
        )
    seconds = time.perf_counter() - started

    return AppRun(
        app=manifest.app,
        windows=len(windows),
        findings=findings,
        report=score(findings, manifest),
        failed_windows=len(errors),
        seconds=seconds,
        errors=errors,
    )


def combined(runs: Sequence[AppRun]) -> Counts:
    """Pooled counts over every app, the same pooling the ablation table uses."""
    return Counts(
        tp=sum(r.report.aggregate.tp for r in runs),
        fp=sum(r.report.aggregate.fp for r in runs),
        fn=sum(r.report.aggregate.fn for r in runs),
        duplicates=sum(r.report.aggregate.duplicates for r in runs),
    )


def by_problem_type(runs: Sequence[AppRun]) -> dict[str, Counts]:
    pooled: dict[str, Counts] = {}
    for run in runs:
        for row in run.report.per_problem_type:
            key = row.problem_type.value
            prev = pooled.get(key, Counts())
            pooled[key] = Counts(
                tp=prev.tp + row.tp,
                fp=prev.fp + row.fp,
                fn=prev.fn + row.fn,
                duplicates=prev.duplicates + row.duplicates,
            )
    return pooled

"""Score Approach D on the 46-problem benchmark.

    python -m experiments.llm_benchmark run [--provider NAME] [--model M]
                                            [--verifier-provider NAME] [--verifier-model M]
                                            [--apps ecommerce blog] [--out report.json]

Free providers: `ollama` (local, no key), `groq`, `gemini`, `openrouter` (free-tier keys).
Paid: `anthropic`, `deepseek`, `openai`. The Verifier defaults to the Discoverer's provider and
model. Costs one Discoverer call per discovered window plus one Verifier call per window the
Discoverer matched; the deterministic configurations need none.
"""

import argparse
import json
import sys
from pathlib import Path

from analyzers.llm.pricing import estimate_cost_usd, summarize
from analyzers.llm.provider import PROVIDER_NAMES, build_provider

from ..groundtruth.manifest import load_manifest
from .runner import by_problem_type, combined, run_app

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFESTS = Path(__file__).resolve().parents[1] / "groundtruth" / "manifests"


def _log(message: str) -> None:
    sys.stderr.write(message + "\n")


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _run(args: argparse.Namespace) -> int:
    discoverer = build_provider(args.provider, args.model)
    verifier = build_provider(
        args.verifier_provider or args.provider, args.verifier_model or args.model
    )
    _log(f"discoverer={discoverer.name} verifier={verifier.name}")

    runs = []
    for app in args.apps:
        _log(f"{app} ...")
        runs.append(
            run_app(
                load_manifest(MANIFESTS / f"{app}.json"),
                REPO_ROOT,
                discoverer,
                verifier,
                max_windows=args.max_windows,
                log=_log,
            )
        )

    total = combined(runs)
    _log(
        f"pooled: tp={total.tp} fp={total.fp} fn={total.fn} "
        f"P={_pct(total.precision)} R={_pct(total.recall)} F1={_pct(total.f1)}"
    )
    _log(summarize("discoverer", discoverer.name, discoverer.usage))
    _log(summarize("verifier", verifier.name, verifier.usage))

    if args.out:
        report = {
            "discoverer": {
                "provider": args.provider,
                "model": discoverer.name,
                **vars(discoverer.usage),
                "costUsd": estimate_cost_usd(discoverer.name, discoverer.usage),
            },
            "verifier": {
                "provider": args.verifier_provider or args.provider,
                "model": verifier.name,
                **vars(verifier.usage),
                "costUsd": estimate_cost_usd(verifier.name, verifier.usage),
            },
            "pooled": total.model_dump(by_alias=True),
            "byProblemType": {
                k: v.model_dump(by_alias=True) for k, v in by_problem_type(runs).items()
            },
            "apps": [
                {
                    "app": r.app,
                    "windows": r.windows,
                    "failedWindows": r.failed_windows,
                    "seconds": r.seconds,
                    "errors": r.errors,
                    "score": r.report.model_dump(by_alias=True),
                    "findings": [
                        f.model_dump(by_alias=True, exclude_none=True) for f in r.findings
                    ],
                }
                for r in runs
            ],
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        _log(f"wrote {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m experiments.llm_benchmark", description=__doc__
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run", help="score Approach D on the ground-truth benchmark")
    run_parser.add_argument("--provider", choices=PROVIDER_NAMES, default="anthropic")
    run_parser.add_argument("--model", help="override the provider's default model")
    run_parser.add_argument("--verifier-provider", choices=PROVIDER_NAMES)
    run_parser.add_argument("--verifier-model")
    run_parser.add_argument("--apps", nargs="+", default=["ecommerce", "blog"])
    run_parser.add_argument("--max-windows", type=int, default=200)
    run_parser.add_argument("--out", type=Path, help="write the JSON report here")
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    parser.error(f"unknown command {args.command!r}")  # pragma: no cover
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

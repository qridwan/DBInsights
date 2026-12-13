"""The stability experiment (M9.4).

    python -m experiments.llm_stability run [--repetitions 5] [--max-windows 50]
                                             [--source-dir PATH] [--out report.json]
                                             [--threshold 0.9]
                                             [--discoverer-provider NAME] [--discoverer-model M]
                                             [--verifier-provider NAME] [--verifier-model M]

Needs a real provider: `ANTHROPIC_API_KEY` (`uv sync --extra explain`) and/or
`DEEPSEEK_API_KEY` (`uv sync --extra deepseek`), matching whichever `--*-provider` you pick.
Each repetition costs one Discoverer call per window, plus one Verifier call per window the
Discoverer matched — this is not free to run. Giving the two roles different providers is how
M9.6 is meant to be exercised for real: does the stability number move when only the Verifier's
provider changes? Each role's token usage and an estimated USD cost (analyzers/llm/pricing.json,
edit it yourself; an unlisted model reports tokens with no cost rather than a guess) are logged
after the run.

Exits 0 only if both the unanimous-decision rate and the fingerprint-consistency rate clear
`--threshold` (default 0.9). DESIGN.md: a bad number here means the pipeline (not the fixtures,
not the prompts alone) needs rethinking before M9.5 reports anything from it.
"""

import argparse
import json
import sys
from pathlib import Path

from analyzers.llm.callsites import find_call_sites
from analyzers.llm.pricing import summarize
from analyzers.llm.provider import PROVIDER_NAMES, build_provider

from .metrics import StabilityReport, measure_stability

DEFAULT_SOURCE_DIR = Path(__file__).resolve().parents[3] / "fixtures" / "llm"


def _log(message: str) -> None:
    sys.stderr.write(message + "\n")


def _report_dict(report: StabilityReport) -> dict:
    return {
        "repetitions": report.repetitions,
        "windowCount": len(report.per_window),
        "unanimousRate": report.unanimous_rate,
        "fingerprintConsistencyRate": report.fingerprint_consistency_rate,
        "windows": [
            {
                "file": w.window.file,
                "startLine": w.window.start_line,
                "callText": w.window.call_text,
                "confirmations": w.confirmations,
                "repetitions": w.repetitions,
                "unanimous": w.unanimous,
                "fingerprintConsistent": w.fingerprint_consistent,
                "fingerprints": sorted(w.fingerprints),
            }
            for w in report.per_window
        ],
    }


def _run(args: argparse.Namespace) -> int:
    windows = find_call_sites(args.source_dir, max_windows=args.max_windows)
    if not windows:
        _log(f"no call sites discovered under {args.source_dir}")
        return 1
    _log(f"{len(windows)} windows, {args.repetitions} repetitions each ...")

    discoverer = build_provider(args.discoverer_provider, args.discoverer_model)
    verifier = build_provider(args.verifier_provider, args.verifier_model)
    report = measure_stability(discoverer, verifier, windows, args.repetitions)

    _log(
        f"unanimous decision rate: {report.unanimous_rate:.1%} "
        f"| fingerprint consistency: {report.fingerprint_consistency_rate:.1%}"
    )
    _log(summarize("discoverer", discoverer.name, discoverer.usage))
    _log(summarize("verifier", verifier.name, verifier.usage))

    if args.out:
        report_dict = _report_dict(report)
        report_dict["usage"] = {
            "discoverer": {"model": discoverer.name, **vars(discoverer.usage)},
            "verifier": {"model": verifier.name, **vars(verifier.usage)},
        }
        args.out.write_text(json.dumps(report_dict, indent=2) + "\n", encoding="utf-8")
        _log(f"wrote {args.out}")

    passed = (
        report.unanimous_rate >= args.threshold
        and report.fingerprint_consistency_rate >= args.threshold
    )
    if not passed:
        _log(f"below threshold ({args.threshold:.0%}): see DESIGN.md before proceeding to M9.5")
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m experiments.llm_stability", description=__doc__
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run", help="measure decision stability across repeated runs"
    )
    run_parser.add_argument("--repetitions", type=int, default=5)
    run_parser.add_argument("--max-windows", type=int, default=50)
    run_parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    run_parser.add_argument("--out", type=Path, help="write the JSON report here")
    run_parser.add_argument("--threshold", type=float, default=0.9)
    run_parser.add_argument("--discoverer-provider", choices=PROVIDER_NAMES, default="anthropic")
    run_parser.add_argument("--discoverer-model", help="override the provider's default model")
    run_parser.add_argument("--verifier-provider", choices=PROVIDER_NAMES, default="anthropic")
    run_parser.add_argument("--verifier-model", help="override the provider's default model")

    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args)
    parser.error(f"unknown command {args.command!r}")  # pragma: no cover - argparse guards this
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

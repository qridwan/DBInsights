"""The accuracy comparison (M9.5).

    python -m experiments.llm_accuracy run [--out report.json]
                                            [--discoverer-provider NAME] [--discoverer-model M]
                                            [--verifier-provider NAME] [--verifier-model M]

Needs a real provider: `ANTHROPIC_API_KEY` (`uv sync --extra explain`) and/or
`DEEPSEEK_API_KEY` (`uv sync --extra deepseek`), matching whichever `--*-provider` you pick.
Costs one Discoverer call per discovered window, plus one Verifier call per window the
Discoverer matched, across every fixture case.

Reports two tables (DESIGN.md), never one blended number: `group == "prisma"` is comparable to
`packages/core`'s own rules; every other group (`drizzle`, `typeorm`, `raw-pg`, `supabase`,
`raw-sql`) is Approach D generalizing to a shape core cannot parse at all. Each role's token
usage and an estimated USD cost (analyzers/llm/pricing.json, edit it yourself) are logged too.
"""

import argparse
import json
import sys
from pathlib import Path

from analyzers.llm.pricing import summarize
from analyzers.llm.provider import PROVIDER_NAMES, build_provider

from .manifest import discover_cases
from .scorer import CaseOutcome, score_all, score_by_group

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FIXTURES_LLM = REPO_ROOT / "fixtures" / "llm"
DEFAULT_FIXTURES_SOURCE_RULES = REPO_ROOT / "fixtures" / "source" / "rules"


def _log(message: str) -> None:
    sys.stderr.write(message + "\n")


def _outcome_dict(outcome: CaseOutcome) -> dict:
    return {
        "group": outcome.case.group,
        "ruleId": outcome.case.rule_id,
        "directory": str(outcome.case.directory),
        "hasNearMiss": outcome.case.has_near_miss,
        "positiveDetected": outcome.positive_detected,
        "nearMissDetected": outcome.near_miss_detected,
    }


def _run(args: argparse.Namespace) -> int:
    cases = discover_cases(args.fixtures_llm, args.fixtures_source_rules, repo_root=REPO_ROOT)
    if not cases:
        _log("no fixture cases found")
        return 1
    _log(f"{len(cases)} fixture cases ...")

    discoverer = build_provider(args.discoverer_provider, args.discoverer_model)
    verifier = build_provider(args.verifier_provider, args.verifier_model)
    outcomes = score_all(discoverer, verifier, cases)
    groups = score_by_group(outcomes)

    for name, score in sorted(groups.items()):
        _log(
            f"{name:10} recall={score.recall if score.recall is not None else float('nan'):.0%} "
            f"near-miss false alarms: {score.near_miss_false_alarms}/{score.near_miss_total}"
        )
    _log(summarize("discoverer", discoverer.name, discoverer.usage))
    _log(summarize("verifier", verifier.name, verifier.usage))

    if args.out:
        report = {
            "groups": {
                name: {
                    "truePositives": s.true_positives,
                    "falseNegatives": s.false_negatives,
                    "recall": s.recall,
                    "nearMissFalseAlarms": s.near_miss_false_alarms,
                    "nearMissTotal": s.near_miss_total,
                    "nearMissFalseAlarmRate": s.near_miss_false_alarm_rate,
                }
                for name, s in groups.items()
            },
            "cases": [_outcome_dict(o) for o in outcomes],
            "usage": {
                "discoverer": {"model": discoverer.name, **vars(discoverer.usage)},
                "verifier": {"model": verifier.name, **vars(verifier.usage)},
            },
        }
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        _log(f"wrote {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiments.llm_accuracy", description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run", help="score Approach D against the fixture conventions"
    )
    run_parser.add_argument("--fixtures-llm", type=Path, default=DEFAULT_FIXTURES_LLM)
    run_parser.add_argument(
        "--fixtures-source-rules", type=Path, default=DEFAULT_FIXTURES_SOURCE_RULES
    )
    run_parser.add_argument("--out", type=Path, help="write the JSON report here")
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

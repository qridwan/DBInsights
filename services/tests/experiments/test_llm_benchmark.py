"""The 46-problem LLM benchmark is scored by the unchanged ground-truth scorer, never by hand.

No real provider is called: a fake one answers every window, so these tests pin the plumbing
(discovery -> pipeline -> scorer -> pooled counts), not any model's behaviour.
"""

import json
from pathlib import Path

import pytest

from analyzers.llm.prompt import verifier_system
from analyzers.llm.provider import (
    OPENAI_COMPATIBLE_PRESETS,
    PROVIDER_NAMES,
    OpenAICompatibleProvider,
    build_provider,
)
from experiments.groundtruth.manifest import Manifest
from experiments.llm_benchmark.runner import by_problem_type, combined, run_app


class AlwaysN1:
    """Claims N+1 for every window, and confirms every claim."""

    name = "fake"

    def complete(self, system: str, user: str) -> str:
        if system == verifier_system():
            return json.dumps({"confirmed": True})
        return json.dumps({"matches": True, "rule_id": "N_PLUS_ONE_IN_LOOP"})


class NeverMatches:
    name = "fake"

    def complete(self, system: str, user: str) -> str:
        return json.dumps({"matches": False})


class Broken:
    name = "fake"

    def complete(self, system: str, user: str) -> str:
        raise ConnectionError("rate limited")


def _app(tmp_path: Path) -> Path:
    root = tmp_path / "apps" / "shop"
    (root / "src").mkdir(parents=True)
    (root / "prisma").mkdir()
    (root / "prisma" / "schema.prisma").write_text("model Order { id Int @id }\n")
    (root / "src" / "route.ts").write_text(
        "export async function GET() {\n"
        "  const orders = await prisma.order.findMany({ take: 10 });\n"
        "  for (const order of orders) {\n"
        "    await prisma.customer.findUnique({ where: { id: order.customerId } });\n"
        "  }\n"
        "}\n"
    )
    return tmp_path


def _manifest(line: int = 3, end: int = 5) -> Manifest:
    return Manifest.model_validate(
        {
            "schemaVersion": 1,
            "app": "shop",
            "sourceRoot": "apps/shop",
            "entries": [
                {
                    "id": "shop-n1-01",
                    "problemType": "n_plus_one",
                    "category": "performance",
                    "file": "src/route.ts",
                    "line": line,
                    "endLine": end,
                    "anchor": "for (const order of orders) {",
                    "endpoint": "GET /api/orders",
                    "expectedRuleId": "N_PLUS_ONE_IN_LOOP",
                    "description": "test",
                    "injectedAt": "2026-01-01T00:00:00Z",
                }
            ],
        }
    )


def test_a_confirmed_finding_on_the_injected_lines_is_a_true_positive(tmp_path):
    repo = _app(tmp_path)
    run = run_app(_manifest(), repo, AlwaysN1(), AlwaysN1())
    assert run.windows >= 1
    assert run.report.aggregate.tp == 1
    assert run.report.aggregate.fn == 0


def test_no_match_means_every_entry_is_a_false_negative(tmp_path):
    repo = _app(tmp_path)
    run = run_app(_manifest(), repo, NeverMatches(), NeverMatches())
    assert run.findings == []
    assert run.report.aggregate.fn == 1
    assert run.report.aggregate.tp == 0


def test_a_provider_failure_is_recorded_per_window_and_does_not_abort_the_run(tmp_path):
    repo = _app(tmp_path)
    run = run_app(_manifest(), repo, Broken(), Broken())
    assert run.failed_windows == run.windows >= 1
    assert all("rate limited" in e for e in run.errors)
    assert run.report.aggregate.fn == 1


def test_pooled_counts_sum_over_apps(tmp_path):
    repo = _app(tmp_path)
    a = run_app(_manifest(), repo, AlwaysN1(), AlwaysN1())
    b = run_app(_manifest(), repo, NeverMatches(), NeverMatches())
    total = combined([a, b])
    assert (total.tp, total.fn) == (1, 1)
    assert by_problem_type([a, b])["n_plus_one"].tp == 1


def test_every_free_and_paid_provider_name_is_selectable():
    assert {"anthropic", "deepseek", "ollama", "groq", "gemini", "openrouter", "openai"} <= set(
        PROVIDER_NAMES
    )
    assert OPENAI_COMPATIBLE_PRESETS["ollama"].free
    assert not OPENAI_COMPATIBLE_PRESETS["openai"].free


def test_ollama_needs_no_key_but_a_keyed_preset_fails_clearly_without_one(monkeypatch):
    provider = OpenAICompatibleProvider("ollama", model="qwen2.5-coder:7b")
    assert provider.name == "qwen2.5-coder:7b"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        build_provider("groq")


def test_unknown_provider_names_are_rejected():
    with pytest.raises(ValueError, match="unknown provider"):
        build_provider("nope")

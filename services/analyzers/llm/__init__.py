"""Approach D: a generalist, LLM-based detector (RQ7). See DESIGN.md before changing anything.

Thesis-only, like every other package under `services/analyzers/` — never extracted into the
product. Unlike them, it is also ORM-agnostic by design, which is the other reason it cannot
live in `packages/core`: core's rules are pure, HTTP-free, and scoped to Prisma.
"""

from .cache import MemoryResultCache, ResultCache, cache_key
from .callsites import find_call_sites
from .contract import KNOWN_RULE_IDS, SEVERITY_BY_RULE, Candidate, RuleId, Verdict
from .parse import LlmPipelineError, parse_candidate, parse_verdict
from .pipeline import PipelineResult, discover, run, run_cached, verify
from .pricing import estimate_cost_usd, load_pricing
from .provider import AnthropicProvider, DeepSeekProvider, Provider, Usage, build_provider
from .redact import redact
from .window import CodeWindow

__all__ = [
    "KNOWN_RULE_IDS",
    "SEVERITY_BY_RULE",
    "AnthropicProvider",
    "Candidate",
    "CodeWindow",
    "DeepSeekProvider",
    "LlmPipelineError",
    "MemoryResultCache",
    "PipelineResult",
    "Provider",
    "ResultCache",
    "RuleId",
    "Usage",
    "Verdict",
    "build_provider",
    "cache_key",
    "discover",
    "estimate_cost_usd",
    "find_call_sites",
    "load_pricing",
    "parse_candidate",
    "parse_verdict",
    "redact",
    "run",
    "run_cached",
    "verify",
]

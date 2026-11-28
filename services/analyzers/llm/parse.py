"""Turns a provider's raw text reply into a validated `Candidate` or `Verdict`, or raises.

Same fenced-JSON tolerance as the explanation layer (`api/explain/explainer.py`): a reply
wrapped in ```json ... ``` is unwrapped before parsing.
"""

import json
import re

from pydantic import ValidationError

from .contract import Candidate, Verdict

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class LlmPipelineError(RuntimeError):
    """A provider's reply could not be turned into a valid `Candidate` or `Verdict`."""


def _unwrap(text: str) -> str:
    stripped = text.strip()
    fenced = _FENCE.fullmatch(stripped)
    return fenced.group(1) if fenced else stripped


def parse_candidate(text: str) -> Candidate:
    try:
        return Candidate.model_validate(json.loads(_unwrap(text)))
    except (json.JSONDecodeError, ValidationError) as error:
        raise LlmPipelineError(f"not a valid candidate: {error}") from error


def parse_verdict(text: str) -> Verdict:
    try:
        return Verdict.model_validate(json.loads(_unwrap(text)))
    except (json.JSONDecodeError, ValidationError) as error:
        raise LlmPipelineError(f"not a valid verdict: {error}") from error

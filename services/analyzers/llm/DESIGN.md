# Approach D: LLM-based, ORM-agnostic detection (M9.0)

Written before any code in this package does real detection. Changing a decision below after
M9.3 fixtures exist means re-running the accuracy comparison, not quietly editing this file.

## RQ7 and hypotheses

**RQ7.** Does a generalist, LLM-based detector reach precision/recall comparable to the
deterministic Prisma-specific approaches (A/B/C) on the problems they already cover, and does it
generalize to ORMs and raw SQL those approaches cannot parse at all — and at what cost to
reproducibility?

- **H6.** On Prisma fixtures, Approach D's recall is comparable to Approach B's; its precision is
  lower (it is not told Prisma's exact call shapes, so it over-triggers more).
- **H7.** Approach D's findings are measurably less stable across repeated runs on the same input
  than any deterministic approach (whose repeat-run stability is 100% by construction).

## What is, and is not, comparable

Approaches A/B/C are pattern-matched against Prisma's specific API shapes. They cannot produce a
finding at all on a Drizzle, TypeORM, `supabase-js`, or raw-SQL codebase — there is nothing to
compare there. So the evaluation (M9.5) has two separate tables, never blended:

1. **Prisma fixtures** — D vs. A/B/C, real comparison, feeds H6.
2. **Cross-ORM fixtures** (M9.3) — D only, reported as generalization evidence, not accuracy
   deltas against approaches that structurally cannot run.

## Where this lives, and why

`services/analyzers/llm/` (Python, thesis-only per `CLAUDE.md`). Not `packages/core`: core's
rules are pure functions with no HTTP and are scoped to Prisma by constraint — this detector calls
an external API and is deliberately ORM-agnostic, which is two separate reasons it cannot live
there. It still emits the shared `Finding` contract (`services/analyzers/finding.py`,
`packages/core/src/models.ts`) so the dashboard, evidence UI, and `services/experiments` harness
treat its output uniformly with the deterministic layers.

## Finding model change

`schemaVersion` bumped **1 → 2** on both sides (`models.ts`, `finding.py`), adding an optional
`detector: "static" | "llm"` field. Absent or `"static"` means a `packages/core` rule produced it;
core itself never sets it (stays pure/deterministic). This is additive — every existing rule still
emits `schemaVersion: 1` and all 107 core tests and 614 Python tests pass unchanged. Done.

`EvidenceSource` is **not** extended with an `"LLM"` value. An LLM finding's evidence still cites
one of the existing sources (`STATIC_SOURCE`, `SQL`, `DECLARED_SCHEMA`, ...) — what changed is who
read the code and wrote the finding, not which kind of evidence it is. Conflating "detector" and
"evidence source" would blur the declared/actual-schema separation the same way merging those two
schemas would (the thing constraint forbids elsewhere).

## Fingerprint strategy — the reproducibility risk

`fingerprint` must be stable across runs and never derived from line numbers (`CLAUDE.md`
constraint #6). An LLM's own wording varies run to run — the current Claude API (`provider.py`)
does not even expose a `temperature` parameter to try pinning that down with, so this is not
optional. So the fingerprint is never derived from anything the model writes (title, body,
severity are free text). It is
derived the same way as the deterministic rules: `(ruleId, filePath, enclosingFunctionName,
normalizedCallExpression)`, where the call-site identification is **my own code's** output (M9.2's
discovery step gives the model a specific, pre-located call site — the model classifies it, it
does not find its own files). This is why M9.4 (stability experiment) exists as a gate: before any
accuracy number from this approach is trusted, the same fixture is run N times and the fraction of
runs reproducing the same fingerprint set is measured and reported. If that number is bad, the
pipeline below needs rethinking before M9.5.

## Architecture: two-stage, multi-agent pipeline

A single prompt-to-finding call is both unverified and expensive to make precise (constraint:
every rule needs explicit `confidence` and `evidence[]` even here). Two independent roles instead:

```
call-site discovery (M9.2, my code, not an LLM)
        |
        v
 ┌─────────────┐      candidate (category, reasoning,        ┌─────────────┐
 │  Discoverer │ ───▶  cited code span, self-rated conf.) ──▶ │   Verifier  │
 │  agent      │                                              │   agent     │
 └─────────────┘                                              └─────────────┘
                                                                      |
                                                     confirm / reject / downgrade
                                                                      v
                                                              Finding (if confirmed)
```

- **Discoverer.** Given one pre-located call-site window (not the whole repo — see M9.2), proposes
  *whether* it matches one of the 5 categories, with its own reasoning and a quoted span of the
  code it is reasoning about. Runs with a prompt specialized per category.
- **Verifier.** A **separate call**, given only the Discoverer's candidate plus the same code
  window (not the Discoverer's reasoning, to avoid rubber-stamping) — independently checks the
  candidate and either confirms, rejects, or downgrades severity/confidence. Only confirmed
  candidates become `Finding`s.
- **Confidence** is derived from agent agreement, not self-report: both agree → `HIGH`, confirmed
  with a downgrade → `MEDIUM`, disagreement is logged as a rejection, never surfaced as `LOW`
  noise. This is what keeps precision from degrading into "whatever the model feels like flagging."
- Each role is configured with its own `Provider` (M9.1) — in principle the Discoverer and
  Verifier can run different models/providers; nothing requires them to match. That is deliberate:
  it is also how M9.6 (second provider) gets tested — swap the Verifier's provider only, and
  check whether confirmation rates move.
- Both agents' raw responses are logged alongside the finding (audit trail), never only the final
  decision — required for the stability experiment and for anyone re-auditing a result later.

## Safety: redaction before anything leaves the machine

M9.1 includes a redaction pass over every code window before it is sent to a provider: strip
values that look like `.env` entries, connection strings (`postgres://`, `mysql://`, ...), and
anything matching common secret/token shapes. This runs regardless of provider and is not
optional per fixture — a real-world repo scan must not be the first time this is tested.

## Open-ended category discovery (post-M9.6)

The Discoverer is no longer limited to the 5 known categories (`KNOWN_RULE_IDS`,
`contract.py`). It still tries to match one of them first; if none applies, it may instead
propose its own category — an invented `SCREAMING_SNAKE_CASE` id, a short title, and its own
severity judgment — rather than only ever answering "no match."

This changes the trust model for severity specifically: for a known category, severity is still
fixed by `SEVERITY_BY_RULE` and the model has no field to override it (a known-category
`Candidate` is not even allowed to carry `severity`/`title` — `extra="forbid"` rejects them).
For a proposed category there is no fixed table to defer to, so the model's own severity is
used, and `Candidate`'s validator requires both `severity` and `title` whenever `rule_id` is not
one of the known 5. Confidence is unaffected either way — still only from Discoverer/Verifier
agreement, never self-report.

`PROMPT_VERSION` bumped to `v2` (a materially different prompt): any `v1` cache entry is a miss
under the new prompt, so the first scan after this change pays full price again before the cache
rebuilds itself.

Scope note: open-ended findings are useful live-product output, but M9.5's accuracy comparison
only ever scores the 5 known categories against the fixture conventions — a proposed category is
not and cannot be "scored" against anything, since nothing defines ground truth for an id the
model just invented. The dashboard's `detector: "llm"` + "AI-detected" badge make these visible
as a different kind of claim regardless of which path produced them.

## Status

## Status

- **M9.1** (done): `Provider`/`AnthropicProvider`, the `Candidate`/`Verdict` structured-output
  contracts, fenced-JSON parsing with a clear `LlmPipelineError` on malformed replies, and the
  redaction pass (`redact.py`).
- **M9.2** (done): `find_call_sites` — the line-based, ORM-agnostic discovery heuristic.
- **M9.3** (done): cross-ORM fixtures under `fixtures/llm/` — Drizzle, TypeORM, raw node-postgres,
  Supabase's JS client, and bare `.sql` files, one positive/near-miss per rule per client (see
  `fixtures/llm/README.md`). Writing these surfaced three real gaps in M9.2's heuristic, now
  fixed: the function-name regex misread `for (...) {`/`while (...) {` as a function definition
  (broke N+1 detection outright); the "is this restricted" check only recognized the literal
  word `where`, missing Drizzle/Supabase's `.eq()`-style filter methods; and a raw `.query()`
  call was classified as a read-or-write by its verb alone, misreading
  `pool.query("DELETE FROM ...")` as a missing-pagination candidate. All three were caught by the
  fixtures themselves before reaching M9.4, which is the point of building them this way.

- **M9.4** (done): `services/experiments/llm_stability` — `measure_stability` runs every
  window `repetitions` times and reports two numbers: the fraction of windows where every
  repetition reached the same confirm/reject decision (`unanimous_rate`), and the fraction of
  confirmed windows whose fingerprint never varied across repetitions
  (`fingerprint_consistency_rate` — expected to be 1.0 by construction, since the fingerprint is
  derived only from structure the caller located; a drop here would mean something non-structural
  leaked into it). `python -m experiments.llm_stability run` exits non-zero if either number is
  below `--threshold` (default 0.9) against `fixtures/llm/`. Not yet run against a real provider —
  that needs `ANTHROPIC_API_KEY` and the `explain` extra, and is real spend, not a free check.

- **M9.5** (done): `services/experiments/llm_accuracy` — `discover_cases` reads the same
  positive/near-miss convention as both fixture trees (`fixtures/source/rules/`,
  `fixtures/llm/`), including pointing the Prisma group's missing-index case at the same shared
  `fixtures/source/schema.prisma` `packages/core`'s own test uses, so that comparison is a fair
  one. `score_case` runs the full two-stage pipeline and reports `recall` (a real number: every
  case has exactly one known-positive example) and `near_miss_false_alarm_rate` — deliberately
  not called "precision": the near-misses are a handful of hand-picked traps, not a
  representative negative sample, so it is a proxy for one specific failure mode, not a general
  false-positive rate. Groups (`prisma` vs. each ORM) are always scored and reported separately,
  never blended into one number. `python -m experiments.llm_accuracy run` wires this to a real
  provider; not yet run for real (same blocker as M9.4 — needs `ANTHROPIC_API_KEY` and the
  `explain` extra, and both cost real spend).

- **M9.6** (done): `DeepSeekProvider` (`analyzers/llm/provider.py`) — DeepSeek's API is OpenAI-
  compatible chat completions over plain HTTPS, so it needs only `httpx` (already a project
  dependency elsewhere; added as its own `deepseek` extra in `pyproject.toml` rather than
  promoted wholesale, since the base install still shouldn't need it), not a dedicated SDK.
  `Provider` is now `@runtime_checkable`, and a test constructs a `DeepSeekProvider` and asserts
  `isinstance(provider, Provider)` directly, plus runs the pipeline with two *different*,
  unrelated `Provider` implementations as Discoverer and Verifier — proof neither `pipeline.py`
  nor `prompt.py` is Anthropic-shaped, not just an assertion in prose. `build_provider(name)` lets
  `llm_stability`/`llm_accuracy`'s CLIs pick a provider per role (`--discoverer-provider`,
  `--verifier-provider`), which is also how M9.6 is meant to be exercised for real later: swap
  only the Verifier's provider and see whether confirmation rates move.

- **Usage and cost tracking** (done): every `Provider` accumulates a `Usage` (calls, input/output
  tokens) read straight back from the API's own response — a hard fact, never estimated. USD
  cost is a separate concern: `pricing.py` reads rates from `pricing.json`, a plain, user-edited
  file, not a hardcoded table in source, because prices are external and time-varying; a model
  missing from it reports tokens with no cost rather than a stale or guessed figure. Both CLIs
  log a `summarize()` line per role after every run and include the raw numbers in `--out`.

- **Cost optimization for the live dashboard feature** (done): two independent levers, both
  measured by real tests, not asserted in prose.
  1. **Result caching** (`cache.py`, `pipeline.run_cached`): a Discoverer/Verifier answer is
     cached by `(prompt version, model, role, the exact message that role was sent)`. A cache
     hit never calls `Provider.complete()` — re-running "Run AI scan" on a project where most
     files are unchanged costs close to nothing. `MemoryResultCache` for CLI/tests;
     `api/dashboard/aicache.py`'s `PostgresResultCache` for the live dashboard, so a hit survives
     across separate clicks and API restarts, not just one process's lifetime.
  2. **Anthropic prompt caching** (`provider.py`): the Discoverer/Verifier system prompt is
     byte-identical on every call, so it is sent with `cache_control: {"type": "ephemeral"}` —
     every call after the first within the cache's TTL gets a steep discount on those tokens.
     `Usage` gained `cache_read_tokens`/`cache_write_tokens`, read straight from the SDK's own
     response; `pricing.py` falls back to the plain input rate (an upper bound, never a guess)
     when `pricing.json` has no discounted rate on file.

  Not done: batching multiple windows into one call (would reduce the fixed per-call system-
  prompt overhead further, but requires parsing a structured array back instead of one object,
  and risks fragility for a saving that caching mostly already captures on repeat runs — left as
  a documented possibility, not pursued, since the first-ever scan of a large project is still
  one call pair per window regardless).

## Open decisions deferred to later milestones

## Open decisions deferred to later milestones

- M9.4/M9.5: actually running either against a real provider, and deciding what to do if the
  stability number comes back bad before trusting anything M9.5 reports (narrower prompts? a
  third arbitration call? accept the noise and report it as a limitation?) — intentionally not
  pre-committing to an answer before seeing the number.
- M9.5 follow-up: cross-ORM missing-index fixtures currently have no near-miss (fixtures/llm/
  README.md) — only the Prisma group's false-alarm rate for that rule means anything yet.

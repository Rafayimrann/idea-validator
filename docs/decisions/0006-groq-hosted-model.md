# 0006: Groq as the hosted model (now openai/gpt-oss-120b)

**Status:** Accepted (Phase 2), amended December 2026 (see the update at the end). Settings:
`LLM_MODEL`, `LLM_BULK_MODEL`, `LLM_RPM`, `LLM_TPM`, `LLM_REASONING_EFFORT` in `.env`.

**Context.** The agents (scorers, skeptic, critic, ideator, gap analyst, niche namer) need a capable
model, and the project has no budget. Every model call already goes through M5 (`tools /llm`), so the
provider can change in one place.

**Decision.** Use Groq's OpenAI-compatible API, with:
- `llama-3.3-70b-versatile` for judgement (scoring, critique, ideas);
- `llama-3.1-8b-instant` for bulk, cheap work (niche names).

M5 adds:
- a client-side rate limiter sized to the free tier (`LLM_RPM=30`, `LLM_TPM=12000`), with retry on
  429 using `Retry-After`;
- JSON mode for structured replies;
- per-run token budgets.

With no key set, `/llm` answers 503 and each caller uses its documented fallback: the heuristic
scorers, keyword niche names, and no debate.

**Why.**
- It's free, fast, and a 70B model is good at rubric scoring.
- The OpenAI-compatible API keeps M5's client small.
- The fallbacks mean the system, the tests and CI all run without a key.

**Cost.**
- The free tier also caps tokens per day for each model (100k a day for the 70B at the time of
  writing). A full eval of 40 ideas, or building the fine-tuning dataset, takes more than one day
  of quota, so both resume:
  - the dataset builder caches teacher replies and stops cleanly on 429;
  - the eval harness re-runs cheaply because finished verdicts are cached.
- When the quota runs out mid-run, the scorers fall back to the heuristic. Such a verdict is
  marked (`fallback_scorers`), never cached, flagged by the eval harness, and refused as a
  baseline.
- Groq can change models or limits. The model id is recorded in every trace and verdict, so a
  change shows up in the drift report.

**Update, December 2026: the Llama models were retired.** When we first ran the system against
Groq, `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` no longer existed for our key (`404
model_not_found`). The text models our key could use were `openai/gpt-oss-120b`,
`openai/gpt-oss-20b` and `qwen/qwen3.8-27b`. All three allow 1,000 requests a day and 8,000 tokens a
minute on the free tier, and all three returned valid JSON for a scoring call.

- **Now:** `openai/gpt-oss-120b` for judgement (the largest, closest to the 70B it replaces) and
  `openai/gpt-oss-20b` for bulk work. `LLM_TPM` is now 8000.
- **Reasoning tokens.** Both are reasoning models: they think before answering, and the thinking
  counts against `max_tokens` and the daily quota. M5 sends `reasoning_effort` from
  `LLM_REASONING_EFFORT` (default `low`). On one scoring call that cut the output from 258 to 86
  tokens. Leave it empty for a model that does not reason, because such a model rejects the field.
- **What broke, and the fix.** Under prompt `scorer@v2`, gpt-oss-120b cited no evidence for
  feasibility, risk and learning. Those are scored from computed features (hours, skills, risk
  flags), and v2 said "if nothing in the evidence supports a score, return an empty list". So
  every verdict was INSUFFICIENT EVIDENCE. Prompt `scorer@v3` (and `scorer_single@v3`) says what
  to cite for those dimensions: the most similar products, which show the scope, data and
  technology of a comparable build. It also says how ids are written, and the validators map a cited
  card id to its retrieved chunk. The rule "no retrieved evidence, no score" is unchanged. The
  smoke test then gave PIVOT, STABLE, 66.5, with all six dimensions scored.

**AI use.** Drafted with AI; decision ours.

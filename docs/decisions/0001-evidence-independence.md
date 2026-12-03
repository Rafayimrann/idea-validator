# 0001: What counts as an independent source and a platform

**Status:** Accepted (Phase 1). Revisit with the Phase 2 labelled set.

**Context.** The evidence gate (Description §5.2) needs "3+ independent sources on 2+ platforms",
and the confidence formula uses `sources`. The description does not define either word. Without a
definition, the gate could be passed by three chunks of one post, or failed by noise.

**Options.**
1. Count retrieved chunks.
2. Count distinct cards among relevant results; platform = the card's `source` (hackernews, github, ...).
3. Count distinct authors/domains (needs author data we do not collect for privacy reasons).

**Decision.** Option 2. A source is a distinct card (one product, post or repository) whose retrieval
similarity is at least `RELEVANT_SIM` (0.62, bge-small cosine). A platform is the card's `source` field.
Computed in code in `services/validators/validators_svc/features.py`, never by a model.

**Why.** Chunks of one card are not independent (rejects 1). Option 3 needs personal data. Distinct
cards are cheap, deterministic and testable (`test_sources_and_platforms_count_only_relevant_distinct_cards`).

**Cost.** Two near-identical Show HN reposts count twice; the similarity threshold is a guess until it
is tuned on the labelled set. Phase 2: add an LLM relevance check before counting.

**AI use.** Drafted with AI; threshold and definition chosen and checked by us.

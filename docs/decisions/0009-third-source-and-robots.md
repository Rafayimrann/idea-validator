# 0009: Dev.to as the third source; robots.txt exemption for official APIs

**Status:** Accepted (Phase 2). `services/scouts`, `ROBOTS_EXEMPT`.

**Context.** The knowledge base needs at least three independent platforms. Product Hunt needs a
token that may never arrive. Reddit's API terms changed. M5 checks robots.txt before every fetch,
and some official API hosts disallow `/` for generic crawlers even though their API documentation
invites programmatic use.

**Decision.**
- Add **Dev.to** (public API, tags `showdev`, `sideprojects`, `buildinpublic`: people launching
  projects, no key). Product Hunt stays as an optional fourth source (`--allow-empty` without a token).
- `ROBOTS_EXEMPT` lists hosts that are official, documented APIs, which we call within their
  published rate limits: `api.github.com`, `api.producthunt.com`, `hacker-news.firebaseio.com`.
  Everything else, including every page the deep search opens, is checked against robots.txt.

**Why.** Robots.txt governs crawlers of web pages. An API whose documentation tells us to call it is
explicit permission, so exempting only those named hosts keeps the rule honest for everything else.

**Cost.**
- Dev.to posts are articles about projects, not product pages, so their cards are noisier.
- The fine-tuning builder skips Dev.to when picking ideas (0013).

**AI use.** Drafted with AI; decision ours.

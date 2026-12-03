# 0002: Available hours and the build-effort estimate

**Status:** Accepted (Phase 1).

**Context.** The feasibility gate compares "estimated build effort" with "the student's available
hours" (§5.2). The profile has hours_per_week, weeks_available and team_size.

**Decision.** `available_hours = hours_per_week × weeks_available × team_size`
(`contracts.Profile.available_hours`). Effort = 60 h base + hours per component detected in the idea
text (web app +40, mobile +60, model training +90, marketplace +80, ...), +40 h if model training is
needed on a laptop, then ×(1 + 0.2 per missing skill), capped at ×1.6
(`validators_svc/features.py`).

**Why.** Simple, explainable on the card ("needs about 100 h of 240 h available"), and testable. It
reproduces the description's example: the same idea can be GO for a team with 200 free hours and
NO-GO for a solo student with 20 (`test_same_idea_differs_by_student_hours`).

**Cost.** Team hours are not perfectly additive (coordination), and keyword detection misses
components that are described in unusual words. Phase 2 lets the feasibility scorer adjust the
component list with evidence; the multiplication stays in code.

**AI use.** Drafted with AI; component hours set by us.

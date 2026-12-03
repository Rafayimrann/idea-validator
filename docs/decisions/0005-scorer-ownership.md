# 0005: Which scorer owns which dimension (including Learning value)

**Status:** Accepted (Phase 1), recorded in `rubrics/index.yaml`.

**Context.** The description has four scorers (Demand and Pain, Competition and Differentiation,
Feasibility for this student, Risk) but six dimensions. Learning and portfolio value has no scorer.

**Decision.** The Feasibility scorer owns both feasibility and learning.

| Scorer | Dimensions |
|---|---|
| demand | demand_pain |
| competition | competition, differentiation |
| feasibility | feasibility, learning |
| risk | risk |

**Why.** Learning value depends on the same inputs as feasibility (the student's skills, interests
and which new skills the idea needs), and those inputs are already in that scorer's prompt. The rubric
loader refuses a set where a dimension is unowned or owned twice.

**Cost.** One scorer carries two dimensions, so one failed call loses both (they fall back to the
heuristic together).

**AI use.** Drafted with AI; decision ours.

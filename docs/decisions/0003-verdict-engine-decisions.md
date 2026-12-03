# 0003: Choices the description leaves open in the Verdict Engine (M11)

**Status:** Accepted (Phase 1). Thresholds and weights are tuned in Phase 3.

**Context.** §5 fixes the gates, formula and thresholds but leaves several details open. Each one
changes verdicts, so it is written down and unit tested (`services/verdict/tests/test_engine.py`).

| Question | Decision | Why |
|---|---|---|
| A scorer abstained (no evidence id) | After the evidence, feasibility and risk gates, any missing dimension gives INSUFFICIENT_EVIDENCE and the card names it | "Abstains instead of guessing" (§5.3). Feasibility and risk gates need no scores, so a clear NO-GO is still reported |
| Weakest dimension | Lowest score; ties go to the heavier weight; on a floor breach, the lowest breached dimension | The dimension that matters most to fix |
| Floor breach and score < T_no | NO-GO | Follows Figure 4: failing the GO test then checking T_no |
| Sensitivity runs | 6 weights × ±20 % (the difference shared in proportion) + least-confident score ±1 = 14 runs; each run re-checks every gate | Matches the guide's `"runs": 14`; a ±1 change to differentiation can flip the duplicate gate |
| Sensitivity on PIVOT/NO-GO | Run for every verdict | The verdict JSON has `stability` for every verdict |
| Rounding | Score rounded to 2 decimals before comparisons | Float noise (69.99999) must not flip a verdict |
| What would make this GO | Smallest single-dimension increase in 0.5 steps that gives GO (a stable GO when the base is a borderline GO); then pairs up to 3.0 total; hours change when the feasibility gate fails. Nothing suggested for evidence, risk, missing-score or low-confidence verdicts | No honest score change fixes those; the card explains them instead |

**Worked example check.** §5.4 is reproduced exactly: 70.5 → GO; feasibility weight −20 % → 69.87 →
PIVOT → "GO, BORDERLINE"; competition 3.0 → 73.5, and 73.07 under the same weight change.

**AI use.** Engine drafted with AI; every rule above reviewed and tested by us.

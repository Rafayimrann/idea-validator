# 0010: Accepted objections lower scores in M11; clarifying questions before scoring

**Status:** Accepted (Phase 2). `config/verdict.yaml` (`penalty_per_objection`, `max_penalty`),
`validators_svc/questions.py`.

**Context.**
- The skeptic raises objections and the critic keeps only those backed by evidence. Those
  objections must change the verdict, or the debate is decoration.
- Vague ideas ("an app for students") get arbitrary scores.

**Decision.**
1. **Penalties live in the verdict engine (M11), not in the scorers.** Each accepted objection lowers
   its dimension's score by 0.5, at most 1.0 per dimension, before the weighted sum. The verdict
   records the penalties, and the UI shows them next to the score. M11 stays a pure function of its
   inputs, so the penalty is explained, replayable and covered by the engine tests.
2. **Clarifying questions.** Before scoring, M9 checks a fixed set of questions with options
   (web or mobile, trained model or existing AI API, ...). It asks one only when the idea text
   leaves it open AND the answers would give different feasibility-gate outcomes: the estimate fits
   the student's hours for one answer but not another. Questions that cannot change the verdict are
   never asked. The run pauses in `WAITING_FOR_ANSWER`, and the chosen option's text is appended
   to the idea version.

**Why.**
- Penalties in M11 keep "what changed the verdict" in one auditable place.
- Questions fix the vague-input problem at the source instead of hiding it behind low confidence.
- Rules, not a model, decide whether to ask, so it is cheap, testable and never asks for nothing.

**Cost.**
- One more pause in the flow.
- The eval harness answers questions automatically (first option, or `answers:` in the labelled set).

**AI use.** Drafted with AI; decision ours.

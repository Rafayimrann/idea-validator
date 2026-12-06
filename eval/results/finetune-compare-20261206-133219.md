# Fine-tuned scorer vs hosted vs heuristic

Test examples: 63 (gold from hand check: 22, from teacher: 41). Dataset: `jobs/finetune/data`.

| backend | usable | MAE | within 0.5 | within 1.0 | invented ids | p50 latency ms | fell back |
|---|---|---|---|---|---|---|---|
| finetuned | 63/63 | 1.175 | 0.302 | 0.683 | 0 | 21501 | 0 |
| heuristic | 63/63 | 1.103 | 0.556 | 0.698 | 0 | None | 0 |

MAE by dimension:

| dimension | finetuned | heuristic |
|---|---|---|
| demand_pain | 1.545 | 3.136 |
| competition | 0.818 | 0.273 |
| differentiation | 0.727 | 0.727 |
| feasibility | 2.091 | 0.545 |
| risk | 1.25 | 1.5 |
| learning | 0.636 | 0.545 |

## Where fine-tuning did not help

- `ft0012:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 1.0 (closer by 4.0). Fine-tuned reason: "Estimated 90 h needed vs 36 h available; the student has required skills (python, html, css) and the compute is a laptop, providing a large margin."
- `ft0042:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 1.0 (closer by 4.0). Fine-tuned reason: "Estimated 140 h needed vs 48 h available; the student’s skills (python, html, css) match the required web‑app components, and the project fits comfortably within the student’s time and skill set."
- `ft0017:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 0.5 (closer by 3.5). Fine-tuned reason: "Estimated 168 h needed vs 120 h available; the student’s skills (python, fastapi, docker) match the web app stack, and the project size is within the student’s portfolio goals."
- `ft0033:competition` (competition): gold 4.0, fine-tuned 2.0, heuristic 4.0 (closer by 2.0). Fine-tuned reason: "Several open‑source projects exist for local‑first health and fitness apps, indicating a few competitors but none dominant."
- `ft0049:competition` (competition): gold 4.0, fine-tuned 2.0, heuristic 4.0 (closer by 2.0). Fine-tuned reason: "Several real‑time OSINT dashboards exist, indicating a few competitors but none dominant."

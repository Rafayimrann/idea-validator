# Fine-tuned scorer vs hosted vs heuristic

Test examples: 63 (gold from hand check: 0, from teacher: 63). Dataset: `jobs/finetune/data`.

| backend | usable | MAE | within 0.5 | within 1.0 | invented ids | p50 latency ms | fell back |
|---|---|---|---|---|---|---|---|
| finetuned | 63/63 | 0.873 | 0.46 | 0.825 | 0 | 18421 | 0 |
| heuristic | 63/63 | 1.325 | 0.46 | 0.683 | 0 | None | 0 |

MAE by dimension:

| dimension | finetuned | heuristic |
|---|---|---|
| demand_pain | 0.909 | 3.773 |
| competition | 0.455 | 0.636 |
| differentiation | 0.636 | 0.909 |
| feasibility | 1.727 | 0.636 |
| risk | 1.0 | 1.25 |
| learning | 0.545 | 0.727 |

## Where fine-tuning did not help

- `ft0012:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 1.0 (closer by 4.0). Fine-tuned reason: "Estimated 90 h needed vs 36 h available; the student has required skills (python, html, css) and the compute is a laptop, providing a large margin."
- `ft0042:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 1.0 (closer by 4.0). Fine-tuned reason: "Estimated 140 h needed vs 48 h available; the student’s skills (python, html, css) match the required web‑app components, and the project fits comfortably within the student’s time and skill set."
- `ft0009:demand_pain` (demand_pain): gold 4.0, fine-tuned 0.0, heuristic 5.0 (closer by 3.0). Fine-tuned reason: "No evidence mentions a user problem or demand for a tool to extract Apple Health data."
- `ft0042:demand_pain` (demand_pain): gold 3.0, fine-tuned 0.0, heuristic 4.0 (closer by 2.0). Fine-tuned reason: "No evidence mentions a user problem or demand for a real-time solar system explorer."
- `ft0017:feasibility` (feasibility): gold 2.0, fine-tuned 5.0, heuristic 0.5 (closer by 1.5). Fine-tuned reason: "Estimated 168 h needed vs 120 h available; the student’s skills (python, fastapi, docker) match the web app stack, and the project size is within the student’s portfolio goals."

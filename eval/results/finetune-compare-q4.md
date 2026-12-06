# Fine-tuned scorer vs hosted vs heuristic

Test examples: 63 (gold from hand check: 0, from teacher: 63). Dataset: `jobs/finetune/data`.

| backend | usable | MAE | within 0.5 | within 1.0 | invented ids | p50 latency ms | fell back |
|---|---|---|---|---|---|---|---|
| finetuned | 63/63 | 1.127 | 0.333 | 0.746 | 0 | 16035 | 0 |
| heuristic | 63/63 | 1.325 | 0.46 | 0.683 | 0 | None | 0 |

MAE by dimension:

| dimension | finetuned | heuristic |
|---|---|---|
| demand_pain | 0.909 | 3.773 |
| competition | 1.0 | 0.636 |
| differentiation | 1.182 | 0.909 |
| feasibility | 1.909 | 0.636 |
| risk | 1.0 | 1.25 |
| learning | 0.727 | 0.727 |

## Where fine-tuning did not help

- `ft0012:feasibility` (feasibility): gold 1.0, fine-tuned 5.0, heuristic 1.0 (closer by 4.0). Fine-tuned reason: "Estimated 90 h needed vs 36 h available, but the student has Python, HTML/CSS skills and a laptop, providing a comfortable margin."
- `ft0009:demand_pain` (demand_pain): gold 4.0, fine-tuned 0.0, heuristic 5.0 (closer by 3.0). Fine-tuned reason: "No evidence mentions a problem or demand for the tool."
- `ft0031:competition` (competition): gold 5.0, fine-tuned 2.0, heuristic 5.0 (closer by 3.0). Fine-tuned reason: "The evidence shows a few open‑source projects that are similar in scope, but none are dominant."
- `ft0042:feasibility` (feasibility): gold 1.0, fine-tuned 4.0, heuristic 1.0 (closer by 3.0). Fine-tuned reason: "Estimated 140 h needed vs 48 h available, but the student has Python, HTML/CSS skills, and the project is browser-based, aligning with the compute and skill set."
- `ft0009:differentiation` (differentiation): gold 2.0, fine-tuned 5.0, heuristic 2.5 (closer by 2.5). Fine-tuned reason: "The idea provides a unique tool for extracting Apple Health data into organized CSV files, offering a missing feature that no existing product addresses."

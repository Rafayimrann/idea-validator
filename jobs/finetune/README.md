# M10t: fine-tuning the scorer

The validators can score with a small fine-tuned model instead of the hosted one
(`SCORER_BACKEND=finetuned`). They send one request per dimension to M10 (`services/scorer`),
which runs the model in a llama.cpp server. If the model fails twice, M10 answers with the hosted
model and sets `fallback_used=true`.

| step | where | command / file |
|---|---|---|
| 1. build the dataset | your machine, local stack running, Groq key set | `python -m finetune.build_dataset --teacher groq --ideas 70` |
| 2. hand-check 60 test examples | both members | `jobs/finetune/data/hand_check.csv` |
| 3. train (QLoRA) + export GGUF | Google Colab, T4 | `jobs/finetune/train_qlora.ipynb` + `config.yaml` |
| 4. serve | Compose or k3d | `models/scorer.gguf` or `./scripts/load-model.sh scorer.gguf` |
| 5. compare | your machine | `python -m finetune.compare --scorer ... --tools ...` |

## 1. Dataset (`finetune/build_dataset.py`)

- **Ideas:** product cards (Show HN launches and GitHub projects) from the knowledge base, each
  turned into a student idea. The card itself is removed from its own evidence. Cards that look
  like an idea in the labelled set (`eval/labelled/ideas.yaml`) are skipped, so the end-to-end
  evaluation stays unseen.
- **Profiles:** the labelled set's student profiles, varied a little.
- **Prompt:** exactly what the validators send to M10 (`build_single_prompt`, `scorer_single@v3`).
  The rubric is at the end, so the six calls for one idea share a prefix and llama.cpp reuses its
  prompt cache. On a CPU this took the median call from 32 s to 7 s.
- **Target:** the teacher's scores and reasons (Groq `openai/gpt-oss-120b` through M5).
  - By default (`--teacher-mode batch`), one call per idea scores all six dimensions with the
    production scorer prompt (`scorer@v3`). That's about 4k tokens per idea instead of about 11k
    for six single calls, and it means the small model learns what the hosted scorer does in
    production.
  - The training examples are still one dimension each, in the M10 prompt.
  - `--teacher heuristic` only checks the pipeline offline; the notebook refuses that data.
- **Quota:** Groq's free tier caps tokens per day for each model (check
  console.groq.com/settings/limits; check it for `openai/gpt-oss-120b` before you start). At about
  4k tokens per idea, 70 ideas take about 250k tokens, so expect 2–3 days. When the cap is reached the
  run stops with "the hosted model is not answering" (exit code 3). Run the same command the next
  day and it continues from `teacher_cache.jsonl`. `--ideas 52` is the smallest run that still gives 300+ examples.
- **Split:** by idea, so no idea is in two splits. Whole ideas go to `test` until it holds 60
  examples; those 60 are listed in `hand_check.csv`.

70 ideas × 6 dimensions = 420 examples (318 train / 42 val / 60 test with the default seed).
Teacher replies are cached in `data/teacher_cache.jsonl`, so a run stopped by Groq's free-tier
limits continues where it stopped. Commit everything in `data/`.

## 2. Hand check

Each member fills `checked_by`, `ok_y_n` and, when the teacher is wrong, `corrected_score`.
`finetune.compare` then uses the corrected scores as gold.

## 3. Training (`train_qlora.ipynb`, settings in `config.yaml`)

The base model is Qwen2.5-1.5B-Instruct, held in 4-bit NF4. LoRA (r 16, alpha 32) is applied to
every attention and MLP projection. Training runs 3 epochs at learning rate 2e-4 with an
effective batch of 16, and loss is counted only on the reply.

The best checkpoint is the one with the lowest validation loss. The notebook writes
`training_log.csv` and `loss.png` (train and validation loss), then merges the adapter and
converts it with the same llama.cpp build the server uses (b6800) to `scorer.gguf` (Q8_0,
about 1.6 GB).

## 4. Serving

- **Compose:** copy the file to `models/scorer.gguf` (git ignores it), set `SCORER_BACKEND=finetuned`
  in `.env`, then run `docker compose --profile finetuned up -d`.
- **k3d:** run `./scripts/load-model.sh scorer.gguf`, set `SCORER_BACKEND=finetuned`, then
  `./scripts/deploy.sh <tag>`. Until a model is loaded, the sidecar idles and M10 uses the hosted
  fallback.
- **Check:** `GET /model` on the scorer shows whether the model is loaded and how many calls each
  backend answered.

## 5. Comparison (`finetune/compare.py`)

This compares fine-tuned, hosted and heuristic scores on the 60 test examples. It reports:

- mean absolute error, the share within 0.5 and within 1.0 of gold;
- how many replies were usable;
- how many evidence ids the model invented (M10 removes them);
- median latency;
- MAE per dimension;
- the cases where fine-tuning did not help (another backend was closer to gold).

Output goes to `eval/results/finetune-compare-*.md`; use it in the report.

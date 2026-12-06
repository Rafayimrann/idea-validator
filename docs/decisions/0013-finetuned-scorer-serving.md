# 0013: Fine-tuned scorer: Qwen2.5-1.5B QLoRA, served by llama.cpp as a sidecar

**Status:** Accepted (Phase 3). `jobs/finetune`, `services/scorer`, `k8s/base/scorer.yaml`.

**Context.** M10 asks for a small fine-tuned model that can score without the hosted model. It has
to be trained for free (Colab T4) and served on a laptop-class CPU, inside the cluster, with no
internet access.

**Decision.**
- **Model:** Qwen2.5-1.5B-Instruct with QLoRA (4-bit NF4, LoRA r 16 on all projections, 3 epochs),
  trained in `train_qlora.ipynb` with the settings in `config.yaml`. It's merged and exported to
  GGUF Q8_0 (about 1.6 GB) with the same llama.cpp build the server image uses (b6800). Q4_K_M (about 1 GB)
  scored clearly worse on the test split (MAE 1.13 against 0.87), so the larger file is used.
- **Export pitfall:** transformers 5 stores rope_theta under rope_parameters, which the b6800 converter does
  not read, so the GGUF defaulted to 1e4 instead of Qwen2.5's 1e6 and scored far worse (MAE 2.0 and up).
  The notebook copies the value back before converting, and the server also passes --rope-freq-base 1000000.
  The adapter is merged into the dequantized 4-bit base it was trained on, not the fp16 original.
- **Data:**
  - One example per (idea, dimension), in exactly the prompt the validators send.
  - Targets come from the Groq teacher: one call per idea scores all six dimensions with the
    production prompt. That's about a third of the tokens of six single calls, which matters with
    a daily token cap.
  - Ideas are drawn from product cards, never from the labelled set.
  - The split is by idea; 60 test examples are checked by hand.
- **Serving:**
  - `scorer_svc` (FastAPI) runs with a llama.cpp server sidecar in one pod.
  - The model loads from a volume (`scripts/load-model.sh`).
  - llama.cpp turns a JSON schema into a grammar, so replies are always valid JSON with short
    reasons.
  - M10 removes evidence ids the request did not offer, retries once, then falls back to Groq
    through M5 and marks `fallback_used`. The validators then apply the same checks as for any
    model: no retrieved evidence cited, no score.
- **Prompt v2:** the rubric moved to the end of the user message, so the six calls for one idea
  share a prefix and llama.cpp reuses its prompt cache. Measured on 4 CPU threads (0.5B test
  model): median call 32 s → 7 s; the first call reads about 1,560 tokens, the next five about 100
  each.

**Why.**
- 1.5B is the largest size that trains on a free T4 and answers in seconds on CPU.
- A sidecar keeps the model private to the scorer (the NetworkPolicy blocks everything else) and
  needs no GPU.
- Grammar-constrained output removes the "invalid JSON" failure class.

**Cost.**
- About 1.2–2 GB memory for the pod.
- A model trained on 320 examples will be weaker than the hosted teacher on some dimensions.
  `finetune.compare` reports where it did not help, and the report must show one such case.

**AI use.** Drafted with AI; decision ours.

#!/usr/bin/env bash
# Copy the fine-tuned GGUF (from the Colab notebook) into the scorer's model volume and restart it.
#   ./scripts/load-model.sh path/to/scorer-q4_k_m.gguf
# Then set SCORER_BACKEND=finetuned in .env and run ./scripts/deploy.sh <tag> again.
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash on Windows: do not rewrite /models/... (a path inside the pod)
MODEL="${1:?usage: load-model.sh <file.gguf>}"
NS=idea-validator
[ -f "$MODEL" ] || { echo "no such file: $MODEL"; exit 1; }
POD=$(kubectl -n "$NS" get pod -l app=scorer -o jsonpath='{.items[0].metadata.name}')
echo "copying $(du -h "$MODEL" | cut -f1) into $POD:/models/scorer.gguf"
kubectl -n "$NS" cp "$MODEL" "$POD:/models/scorer.gguf.part" -c llama
kubectl -n "$NS" exec "$POD" -c llama -- mv /models/scorer.gguf.part /models/scorer.gguf
kubectl -n "$NS" rollout restart deploy/scorer
kubectl -n "$NS" rollout status deploy/scorer --timeout=300s
kubectl -n "$NS" exec deploy/scorer -c scorer -- python -c \
  "import json,urllib.request;print(json.load(urllib.request.urlopen('http://localhost:8000/model')))"

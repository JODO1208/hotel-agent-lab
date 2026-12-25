#!/bin/bash
# LoRA fine-tuning of the small model (Version 11), all local. Run from the repository root after `python -m app.training.build data`.
set -euo pipefail
ROOT=data/models/lora
START=$(date +%s)
"$ROOT/venv/bin/mlx_lm.lora" --model "$ROOT/base" --train --data "$ROOT/data" --adapter-path "$ROOT/adapter" \
  --mask-prompt --num-layers 16 --batch-size 4 --iters "${ITERS:-300}" --learning-rate 1e-4 --seed 11 \
  --steps-per-report 25 --steps-per-eval 25 --val-batches -1 --save-every 25 --max-seq-length 1024 2>&1 | tee "$ROOT/train.log"
echo "scale=2; ($(date +%s) - START_) / 60" | sed "s/START_/$START/" | bc > "$ROOT/minutes.txt"
(cd backend && .venv/bin/python -m app.training.report best)
for m in base tuned; do "$ROOT/venv/bin/python" backend/app/training/predict.py "$ROOT" "$m"; done

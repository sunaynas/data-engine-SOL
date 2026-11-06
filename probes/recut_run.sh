#!/usr/bin/env bash
# Re-cut clips: Gemini, then Molmo2 and Qwen one at a time. Each local model's weights are removed once all 45 replies
# are cached and scored. Stops before a download that would leave under 18 GB free.
set -uo pipefail
cd ~/Desktop/data-engine-SOL
CLIPS=data/probe_recut/clips.jsonl
CACHE=~/.cache/huggingface/hub
~/miniconda3/envs/ie-extract/bin/python probes/s2_extract.py --run-id s2-recut-gemini --clips $CLIPS --max-usd 0.80 2>&1 | tail -30
remove_weights() {  # this cache keeps blobs outside the model folder, so follow the links
  ~/miniforge3/envs/vlm-probe/bin/python - "$CACHE/$1" <<'P'
import os, shutil, sys
root = sys.argv[1]
for d, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(d, f)
        if os.path.islink(p) and os.path.exists(os.path.realpath(p)):
            os.remove(os.path.realpath(p))
shutil.rmtree(root)
P
}
run_model() {  # run_id family repo revision cache_folder need_gb
  local free=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
  if [ "$free" -lt $(( $6 + 18 )) ]; then echo "SKIP $1: ${free} GB free, needs $6 GB + 18 GB floor"; return 1; fi
  bash probes/b_run_model.sh 19000 "$1" "$2" "$3" "$4" --max-new-tokens 2048 --clips $CLIPS 2>&1 | tail -6 | cut -c1-300
  local n=$(ls runs/$1/raw 2>/dev/null | wc -l)
  echo "$1 raw replies: $n"
  if [ "$n" -eq 45 ] && [ -f runs/$1/summary.json ]; then remove_weights "$5"; echo "removed $5"; else echo "KEPT $5"; fi
  df -h / | tail -1
}
run_model s2-recut-molmo2-8b molmo2 allenai/Molmo2-8B e28fa28597e5ec5e0cca2201dd8ab33d48bc4a1b models--allenai--Molmo2-8B 35
run_model s2-recut-qwen3vl8b qwen3vl Qwen/Qwen3-VL-8B-Instruct 0c351dd01ed87e9c1b53cbc748cba10e6187ff3b models--Qwen--Qwen3-VL-8B-Instruct 18

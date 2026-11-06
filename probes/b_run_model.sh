#!/usr/bin/env bash
# Task B: wait up to 30 min for GPU room and the shared lock, then run one constrained extraction with a 1 Hz whole-GPU
# memory log (includes other users' jobs; the baseline before the model loads is logged). Exit 75: never got the GPU.
# Usage: b_run_model.sh <need_free_mib> <run_id> <family> <repo> <revision> [extra args for s2_extract_local.py]
set -uo pipefail
NEED=$1; RUN_ID=$2; FAMILY=$3; REPO_ID=$4; REV=$5; shift 5
cd ~/Desktop/data-engine-SOL
PY=~/miniforge3/envs/vlm-probe/bin/python
RUN=runs/$RUN_ID; mkdir -p "$RUN"
LOCK=~/vla-recon/.gpu_big.lock
deadline=$(( $(date +%s) + 1800 ))
while :; do
  free=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits)
  if [ "$free" -ge "$NEED" ]; then
    flock -n -E 75 "$LOCK" bash -c '
      nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits > "$0/vram_baseline.txt"
      nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 1000 >> "$0/vram.csv" & SMI=$!
      nice -n 10 "$@" 2>&1 | tee -a "$0/run.log"; rc=${PIPESTATUS[0]}
      kill $SMI 2>/dev/null; exit $rc' "$RUN" "$PY" probes/s2_extract_local.py --family "$FAMILY" --repo "$REPO_ID" \
        --revision "$REV" --run-id "$RUN_ID" --constrained --prompt-variant plain "$@"
    rc=$?
    [ $rc -ne 75 ] && exit $rc
    why="lock held"
  else
    why="free=${free}MiB need=${NEED}MiB"
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then echo "GAVE UP after 30 min: $why; $(date)" | tee -a "$RUN/blocked.log"; exit 75; fi
  echo "waiting: $why; $(date +%T)"; sleep 60
done

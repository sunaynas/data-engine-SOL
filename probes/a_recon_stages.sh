#!/usr/bin/env bash
# Task A: run SimFoundry stages one at a time with the SAM3 stand-in; per stage: rc, wall time, peak whole-GPU memory,
# new output files. Whole-GPU memory includes other users' jobs: the baseline at stage start is logged next to the peak.
# Usage: a_recon_stages.sh <run_dir> "<stage ids>" [hydra overrides...]
# Env: SCENE (default clip_A_task), SEGMENTER=sam3 to use real SAM 3 instead of the Grounding DINO + SAM 2.1 stand-in.
set -uo pipefail
RUN=$(realpath "$1"); STAGES=$2; shift 2
SCENE=${SCENE:-clip_A_task}
REPO=~/vla-recon/repos/SimFoundry
VIDEO=${VIDEO:-~/vla-recon/results/2026-10-22/clips/clip_A_task.mp4}
mkdir -p "$RUN/stage_logs"
export PATH=~/miniforge3/bin:$PATH MAMBA_ROOT_PREFIX=~/miniforge3 OMNIGIBSON_HEADLESS=1 OMNI_KIT_ACCEPT_EULA=YES
if [[ "${SEGMENTER:-gdino_sam2}" == sam3 ]]; then unset SIMFOUNDRY_SEGMENTER; else export SIMFOUNDRY_SEGMENTER=gdino_sam2 SIMFOUNDRY_GDINO_BOX_THRESHOLD=0.3; fi
export SIMFOUNDRY_SPEND_LEDGER="$RUN/gemini_ledger.jsonl" SIMFOUNDRY_SPEND_CAP_USD=${SPEND_CAP:-3.00}
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export CACHE_MODE=1 SIMFOUNDRY_MODEL_CACHE_DIR="$RUN/gemini_cache"
set -a; . ~/Desktop/data-engine-SOL/.env; set +a
cd "$REPO"
for s in $STAGES; do
  stamp=$(mktemp "$RUN/.stamp.XXXX")
  exec 9>~/vla-recon/.gpu_big.lock; flock 9
  ~/Desktop/data-engine-SOL/probes/gpu_wait.sh "$RUN/gpu_waits.log"  # re-check after the lock (waiting for it can be long)
  base=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 1000 > "$RUN/stage_logs/vram_$s.csv" 9>&- &
  SMI=$!
  t0=$(date +%s)  # from taking the lock: "time" no longer includes waiting for it
  nice -n 10 bash scripts/pipeline/A_reconstruction/run.sh --no-stream --scene-name "$SCENE" --video-fpath "$VIDEO" \
    --include "$s" -- s7_mesh.low_vram=true "$@" > "$RUN/stage_logs/stage_$s.log" 2>&1 9>&-
  rc=$?
  exec 9>&-
  kill $SMI 2>/dev/null; wait $SMI 2>/dev/null
  peak=$(sort -n "$RUN/stage_logs/vram_$s.csv" | tail -1)
  find "Data/$SCENE" -type f -newer "$stamp" | sed "s|Data/$SCENE/||" | sort > "$RUN/stage_logs/outputs_$s.txt"
  n=$(wc -l < "$RUN/stage_logs/outputs_$s.txt"); rm -f "$stamp"
  echo "stage=$s rc=$rc time=$(( $(date +%s) - t0 ))s gpu_mib_start=$base gpu_mib_peak=${peak:-NA} new_files=$n" | tee -a "$RUN/stages.tsv"
  if [[ $rc -ne 0 ]]; then break; fi
done

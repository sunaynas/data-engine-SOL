#!/usr/bin/env bash
# B4: wait for the main reconstruction (b4_prep.sh) and the env installs, then run SimFoundry's background add-on on it.
set -uo pipefail
P=$(dirname "$(realpath "$0")"); SF=~/vla-recon/repos/SimFoundry; export B4_RUN=$(realpath $P/../runs/b4/clip_A)
while pgrep -f "bash probes/b4_prep.sh" > /dev/null || pgrep -f "^bash b4_setup" > /dev/null; do sleep 30; done
grep -q PREPDONE $P/../runs/b4/prep.log || { echo "main reconstruction did not finish; see runs/b4/prep.log"; exit 1; }
[ $(df --output=avail -BG ~ | tail -1 | tr -dc 0-9) -lt 40 ] && { echo "under 40 GB free disk, stopping"; exit 1; }
export PATH=$P/b4_shim:~/miniforge3/bin:$PATH MAMBA_ROOT_PREFIX=~/miniforge3 SPEND_CAP=0 GCLOUD_PROJECT=local-no-cloud SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 OMNIGIBSON_HEADLESS=1
cd $SF && bash scripts/pipeline/A_reconstruction/stages/auto_bg_reconstruction/run_auto_align.sh b4_clip_A ~/vla-recon/results/2026-10-22/clips/clip_A_task.mp4 \
  --num-frames 350 --floor-category "kitchen countertop"; echo "BGDONE rc=$?"

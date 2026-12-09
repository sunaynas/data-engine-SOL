#!/usr/bin/env bash
# B1: which of stages 6 / 7 / 8 makes SimFoundry runs differ. Same stage-5 output as Dec 4 §6h-6i
# (Data/clip_A_task_general_v015b), same overrides; SimFoundry local be61fc8 (per-stage seeds; default = global seed 0).
#   base     stages 6-12, all seeds 0
#   rep78    stage 6 from base; 7-12 at seed 0 again (are 7-8 deterministic?)
#   s6_N     stage 6 at seed N, 7-12 at 0           (N = 1, 2)
#   s7_N     stage 6 from base; 7 at N; 8-12 at 0   (N = 1, 2)
#   s8_N     stages 6-7 from base; 8 at N; 10-12 at 0
set -uo pipefail
cd ~/Desktop/data-engine-SOL
D=~/vla-recon/repos/SimFoundry/Data
export SEGMENTER=sam3 SPEND_CAP=0 SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 SIMFOUNDRY_FLUX_OFFLOAD=group SIMFOUNDRY_FLUX_OFFLOAD_TYPE=leaf_level
FCAT="s5_scene.force_categories=[dish rack,cutting board,spatula,strainer,pot,pan,bowl,oranges,potholder,rice cooker,trash bag,soap bottle,sponge,spoon,drain strainer]"
run() {  # run <variant> "<copy stage dirs from base>" "<stages>" [extra overrides]
  local V=$1 CP=$2 ST=$3; shift 3
  local N=b1_$V R=runs/b1/$V
  if [ ! -d $D/$N ]; then
    mkdir $D/$N && cp -a $D/clip_A_task_general_v015b/s{1,2,3,4,5}_* $D/$N/
    for c in $CP; do cp -a $D/b1_base/${c}_* $D/$N/; done
  fi
  mkdir -p $R
  for s in $ST; do probes/gpu_wait.sh $R/gpu_waits.log
    if [ $s = 6 ]; then X=1; else X=; fi
    SCENE=$N XFORMERS_IGNORE_FLASH_VERSION_CHECK=$X bash probes/a_recon_stages.sh $R $s s3_ground.img_idx=2 s5_scene.removal_model=flux \
      s6_upsample.model=flux s5_scene.min_valid_pixel_prop=0.15 s6_upsample.include_invalid=false seed=0 "$FCAT" "$@"
    tail -1 $R/stages.tsv | grep -q rc=0 || { echo "$N stage $s failed" | tee -a runs/b1/queue.log; return 1; }
  done
  echo "$(date '+%F %T') done $V" >> runs/b1/queue.log; }
mkdir -p runs/b1
while pgrep -f run_queue2.sh > /dev/null; do sleep 60; done   # A5 reconstructions first
echo "$(date '+%F %T') start (SimFoundry $(git -C ~/vla-recon/repos/SimFoundry rev-parse --short HEAD), data-engine $(git rev-parse --short HEAD))" >> runs/b1/queue.log
run base "" "6 7 8 10 11 12" || exit 1
run rep78 "s6" "7 8 10 11 12"
for n in 1 2; do run s8_$n "s6 s7" "8 10 11 12" s8_pose.seed=$n; done
for n in 1 2; do run s7_$n "s6" "7 8 10 11 12" s7_mesh.seed=$n; done
for n in 1 2; do run s6_$n "" "6 7 8 10 11 12" s6_upsample.seed=$n; done

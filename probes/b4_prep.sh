#!/usr/bin/env bash
# B4: SimFoundry main reconstruction of the kitchen clip in splat-prep mode (all 350 frames, 672x384), stages 1b-14.
# Input of the background add-on. $0: local Qwen / FLUX. Every stage waits for other GPU users (a_recon_stages.sh).
set -uo pipefail
P=$(dirname "$(realpath "$0")"); SF=~/vla-recon/repos/SimFoundry; SPY=~/miniforge3/envs/simfoundry/bin/python
RUN=$P/../runs/b4/clip_A; mkdir -p $RUN; RUN=$(realpath $RUN); N=350
export SCENE=b4_clip_A VIDEO=~/vla-recon/results/2026-10-22/clips/clip_A_task.mp4 SEGMENTER=sam3 SPEND_CAP=0 SIMFOUNDRY_VLM_BACKEND=qwen3vl \
  SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 SIMFOUNDRY_FLUX_OFFLOAD=group SIMFOUNDRY_FLUX_OFFLOAD_TYPE=leaf_level XFORMERS_IGNORE_FLASH_VERSION_CHECK=1
COMMON=(s1_video.splat_prep=true s1_video.n_subsampled_frames=$N s1_video.target_w=672 s1_video.target_h=384
        s3_ground.img_idx=auto s3_ground.frame_selection.mode=heuristic s5_scene.removal_model=flux s6_upsample.model=flux
        s5_scene.min_valid_pixel_prop=0.15 s6_upsample.include_invalid=false)
stages() { local ids=$1; shift; for s in $ids; do
  bash $P/a_recon_stages.sh $RUN $s "${COMMON[@]}" "$@"; [[ $(tail -1 $RUN/stages.tsv) == *"stage=$s rc=0"* ]] || { echo "FAILED stage $s"; exit 1; }; done; }
FROM=${FROM:-1b}
if [[ $FROM == 1b ]]; then
  stages "1b 2 3 4"
  IDX=$($SPY -c "import json;print(json.load(open('$SF/Data/$SCENE/s3_ground/frame_selection.json'))['selected_idx'])")
  FRAME=$(ls $SF/Data/$SCENE/s1_video/frames_subsampled_$N/*.png | sort | sed -n "$((IDX + 1))p"); echo "frame idx=$IDX $FRAME" > $RUN/frame.txt
  (cd $SF && $P/gpu_locked.sh $RUN/gpu_waits.log nice -n 10 $SPY $P/g_object_list.py --image $FRAME --out $RUN/object_list) > $RUN/object_list.log 2>&1
  $SPY -c "import json;print(json.load(open('$RUN/object_list/object_list.json'))['hydra_override'])" >> $RUN/frame.txt
  FROM=5
fi
FC=$(sed -n 2p $RUN/frame.txt); all="5 6 7 8 10 11 12 13 14"; stages "$(echo "$all" | grep -oE "(^| )$FROM( .*|$)")" "$FC"
echo PREPDONE

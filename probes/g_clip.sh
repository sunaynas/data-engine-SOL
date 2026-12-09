#!/usr/bin/env bash
# Whole clip -> settled MuJoCo scene, same steps and constants for every clip, $0 (local models only).
# Needs SimFoundry stages 1-2 already run for <scene> (frames + depth).
#
# Usage: g_clip.sh <simfoundry_scene_name> <video.mp4> <run_dir>
#   3-4    SimFoundry: frame chosen by SimFoundry's own heuristic (img_idx=auto, mode=heuristic: no VLM call),
#          support plane, world frame
#   list   g_object_list.py: object names from one fixed Qwen3-VL prompt on that frame
#   masks  r3_env_masks.py: SAM 3 counter / wall / hand masks on that frame (fixed prompts)
#   5-12   SimFoundry: FLUX removal + completion, Qwen text calls, invented-object threshold 0.15 (§6h), SPEND_CAP=0
#   mv     w1_track_masks.py: SAM 3 masks of every object in the clip's other frames (GPU, seconds); skipped if
#          <run_dir>/mv_masks/masks.npz exists. Its object list comes from r1_build_mjcf.py (CPU) in <run_dir>/mv_build.
#   pipe   g_pipeline.sh with MV_MASKS: env fit, snap, multi-view fit (§8; every third frame with masks held out and
#          scored), hull proxies, background, sampled-search settle (no IoU on the input frame: no reference masks)
# GPU steps take ~/vla-recon/.gpu_big.lock (a_recon_stages.sh) and are logged with peak memory in <run_dir>/stages.tsv.
# Before every GPU step, gpu_wait.sh blocks while another user's process is on the GPU (waits in gpu_waits.log), so
# someone arriving mid-run waits at most one stage. stages.tsv "time" includes any wait for our own GPU lock.
set -euo pipefail
SCENE=$1; VIDEO=$(realpath "$2"); RUN=$(realpath -m "$3")
P=$(dirname "$(realpath "$0")")
SF=~/vla-recon/repos/SimFoundry
SPY=~/miniforge3/envs/simfoundry/bin/python
mkdir -p "$RUN"
export SCENE VIDEO SEGMENTER=sam3 SPEND_CAP=0 SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 \
  SIMFOUNDRY_FLUX_OFFLOAD=group SIMFOUNDRY_FLUX_OFFLOAD_TYPE=leaf_level
COMMON=(s3_ground.img_idx=${IMG_IDX:-auto} s3_ground.frame_selection.mode=heuristic s5_scene.removal_model=flux
        s6_upsample.model=flux s5_scene.min_valid_pixel_prop=0.15 s6_upsample.include_invalid=false)
# include_invalid=false: real2sim_cfg.yaml ships include_invalid: true, which makes stage 6 process objects stage 5
# marked invalid, i.e. the 0.15 threshold has no effect without it (found Dec 3, §6h).
# IMG_IDX (B5): force the frame index instead of SimFoundry's heuristic (default auto)
FROM=${FROM:-3}  # resume: 3 (all), 5, 6, 7 or pipe; earlier steps are read back from <run_dir>/frame.txt

stages() {  # stages "<ids>" [extra overrides]: one stage at a time, each after gpu_wait.sh; stop on a failure
  local ids=$1; shift
  for s in $ids; do
    "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
    bash "$P/a_recon_stages.sh" "$RUN" "$s" "${COMMON[@]}" "$@"
    local last; last=$(tail -1 "$RUN/stages.tsv")
    [[ $last == *"stage=$s rc=0"* ]] || { echo "stage failed: $last" >&2; exit 1; }
  done
}

if [[ $FROM == 3 ]]; then
  stages "3 4"
  SEL="$SF/Data/$SCENE/s3_ground/frame_selection.json"
  if [[ -n "${IMG_IDX:-}" ]]; then IDX=$IMG_IDX; else IDX=$($SPY -c "import json;print(json.load(open('$SEL'))['selected_idx'])"); fi
  FRAME=$(ls "$SF/Data/$SCENE/s1_video/frames_subsampled_15/"*.png | sort | sed -n "$((IDX + 1))p")
  echo "frame idx=$IDX $FRAME" | tee "$RUN/frame.txt"
  cd "$SF"
  "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
  "$P/gpu_locked.sh" "$RUN/gpu_waits.log" nice -n 10 $SPY "$P/g_object_list.py" --image "$FRAME" --out "$RUN/object_list" > "$RUN/object_list.log" 2>&1
  FC=$($SPY -c "import json;print(json.load(open('$RUN/object_list/object_list.json'))['hydra_override'])")
  echo "$FC" | tee -a "$RUN/frame.txt"
  "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
  "$P/gpu_locked.sh" "$RUN/gpu_waits.log" nice -n 10 $SPY "$P/r3_env_masks.py" --frame "$FRAME" --out "$RUN/env_masks" > "$RUN/env_masks.log" 2>&1
  cd - > /dev/null
else
  FC=$(sed -n 2p "$RUN/frame.txt")
  echo "resuming from $FROM with $(head -1 "$RUN/frame.txt"); $FC"
fi

case $FROM in 3|5) XFORMERS_IGNORE_FLASH_VERSION_CHECK=1 stages "5 6" "$FC" ;; 6) XFORMERS_IGNORE_FLASH_VERSION_CHECK=1 stages "6" "$FC" ;; esac
case $FROM in 3|5|6|7) stages "7 8 10 11 12" "$FC" ;; esac
if [[ ! -f "$RUN/mv_masks/masks.npz" ]]; then
  nice ~/miniconda3/envs/ie/bin/python "$P/r1_build_mjcf.py" --scene-dir "$SF/Data/$SCENE" --out "$RUN/mv_build" > "$RUN/mv_build.log"
  "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
  (cd "$P" && "$P/gpu_locked.sh" "$RUN/gpu_waits.log" nice -n 10 $SPY w1_track_masks.py --spec "$RUN/mv_build/scene_spec.json" \
    --out "$RUN/mv_masks") > "$RUN/mv_masks.log" 2>&1
fi
MV_MASKS="$RUN/mv_masks" bash "$P/g_pipeline.sh" "$SF/Data/$SCENE" "$RUN/env_masks/env_masks.npz" "$RUN/pipeline"

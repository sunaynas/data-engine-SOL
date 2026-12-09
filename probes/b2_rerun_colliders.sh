#!/usr/bin/env bash
# B2: re-run g_pipeline.sh steps 4-6 (proxies, background, settle) of a finished pipeline run with VLM-chosen colliders
# (f5_proxies.py --choices). Steps 1-3b are reused from the base run, so only the colliders differ from it.
# Usage: b2_rerun_colliders.sh <base_pipeline_out> <choices.json> <env_masks.npz> <out> [<iou_bodies_json> <iou_ref_npz>]
set -euo pipefail
BASE=$(realpath "$1"); CH=$(realpath "$2"); MASKS=$(realpath "$3"); OUT=$(realpath -m "$4"); BODIES=${5:-}; REF=${6:-}
PY=~/miniconda3/envs/ie/bin/python; P=$(dirname "$(realpath "$0")")
mkdir -p "$OUT"; git -C "$P" rev-parse HEAD > "$OUT/git_sha.txt"; git -C "$P" status --porcelain -- . >> "$OUT/git_sha.txt"
SPEC3="$BASE/3_snap/scene_spec.json"; [[ -f "$BASE/3b_mvfit/scene_spec.json" ]] && SPEC3="$BASE/3b_mvfit/scene_spec.json"
echo "base $BASE spec $SPEC3 choices $CH" > "$OUT/inputs.txt"
nice $PY "$P/f5_proxies.py" --spec "$SPEC3" --proxy hull --choices "$CH" --out "$OUT/4_proxies" > "$OUT/4_proxies.log"
nice $PY "$P/g_background.py" --spec "$OUT/4_proxies/scene_spec.json" --env-fit "$BASE/2_env/env_fit.json" --masks "$MASKS" --out "$OUT/5_bg" > "$OUT/5_bg.log"
EVAL=(--bodies '{}'); [[ -n "$BODIES" ]] && EVAL=(--bodies "$BODIES" --ref "$REF")
__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 nice $PY "$P/f1_settle.py" --spec "$OUT/5_bg/scene_spec.json" --variants search --search-rollout-s 1.0 \
  "${EVAL[@]}" --out "$OUT/6_settle" > "$OUT/6_settle.log"
echo "done: $OUT/6_settle/search/settle.json"

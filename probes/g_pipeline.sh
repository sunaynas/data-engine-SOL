#!/usr/bin/env bash
# General scene pipeline: SimFoundry scene dir -> settled MuJoCo scene. Same code and constants for every scene; the
# only inputs are the scene dir, the environment masks for its frame, and an output dir. Evaluation (IoU against
# reference masks) is optional and does not feed back into any step.
#
# Usage: [MV_MASKS=<dir>] g_pipeline.sh <simfoundry_scene_dir> <env_masks.npz> <out_dir> [<iou_bodies_json> <iou_ref_npz>]
#   1 build     r1_build_mjcf.py   objects + poses from stage 11/8; labels = SimFoundry categories; frame = stage 5's
#   2 env       r3_env_fit.py      counter / shelf / wall / floor box colliders from the frame depth; horizontal supports
#                                  from all depth not under an object or the person (no counter prompt)
#   3 snap      f1_snap.py         each object re-fitted to the same frame depth inside its stage-5 mask
#   3b mvfit    w2_multiview_fit.py (only if MV_MASKS=<w1_track_masks.py out dir> is set): each object re-placed to
#                                  match its masks in other frames of the clip (DA3 poses); every third frame with masks
#                                  held out and scored with w3_eval_views.py (snap vs fit) into 3b_mvfit/heldout.json
#   4 proxies   f5_proxies.py      objects under 3 cm discarded (listed); convex hull of the visual mesh, or an open
#                                  tray for containers (by geometry); levelling
#   5 bg        g_background.py    visual-only background mesh from the frame depth (holes: support planes)
#   6 settle    f1_settle.py       sampled 6-DoF pose search, lowest object first, each candidate simulated 1 s in
#                                  MuJoCo (g_pose_search.py, REST3D-style; report §6f-g), then the 2 s settle;
#                                  rendered on the CPU (Mesa llvmpipe), so the shared GPU is not used
set -euo pipefail
SD=$(realpath "$1"); MASKS=$(realpath "$2"); OUT=$(realpath -m "$3")
BODIES=${4:-}; REF=${5:-}
PY=~/miniconda3/envs/ie/bin/python
P=$(dirname "$(realpath "$0")")
mkdir -p "$OUT"
git -C "$P" rev-parse HEAD > "$OUT/git_sha.txt"
git -C "$P" status --porcelain -- . >> "$OUT/git_sha.txt"
nice $PY "$P/r1_build_mjcf.py" --scene-dir "$SD" --out "$OUT/1_build" > "$OUT/1_build.log"
nice $PY "$P/r3_env_fit.py" --base-run "$OUT/1_build" --masks "$MASKS" --support-from-depth --out "$OUT/2_env" > "$OUT/2_env.log"
nice $PY "$P/f1_snap.py" --env-spec "$OUT/2_env/scene_spec.json" --out "$OUT/3_snap" > "$OUT/3_snap.log"
SPEC3="$OUT/3_snap/scene_spec.json"
if [[ -n "${MV_MASKS:-}" ]]; then
  MV=$(realpath "$MV_MASKS")
  (cd "$P" && nice $PY w2_multiview_fit.py --spec "$SPEC3" --masks "$MV" --fit-frames auto --out "$OUT/3b_mvfit") > "$OUT/3b_mvfit.log" 2>&1
  HELD=$($PY -c "import json;print(','.join(map(str,json.load(open('$OUT/3b_mvfit/mv_fit.json'))['heldout_frames'])))")
  [[ -n "$HELD" ]] && (cd "$P" && nice $PY w3_eval_views.py --spec "$SPEC3" "$OUT/3b_mvfit/scene_spec.json" --names snap mvfit \
    --masks "$MV" --frames "$HELD" --out "$OUT/3b_mvfit/heldout.json") >> "$OUT/3b_mvfit.log" 2>&1
  SPEC3="$OUT/3b_mvfit/scene_spec.json"
fi
nice $PY "$P/f5_proxies.py" --spec "$SPEC3" --proxy hull --out "$OUT/4_proxies" > "$OUT/4_proxies.log"
nice $PY "$P/g_background.py" --spec "$OUT/4_proxies/scene_spec.json" --env-fit "$OUT/2_env/env_fit.json" --masks "$MASKS" --out "$OUT/5_bg" > "$OUT/5_bg.log"
EVAL=(--bodies '{}'); [[ -n "$BODIES" ]] && EVAL=(--bodies "$BODIES" --ref "$REF")
__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 nice $PY "$P/f1_settle.py" --spec "$OUT/5_bg/scene_spec.json" --variants search --search-rollout-s 1.0 \
  "${EVAL[@]}" --out "$OUT/6_settle" > "$OUT/6_settle.log"
echo "done: $OUT/6_settle/search/settle.json"

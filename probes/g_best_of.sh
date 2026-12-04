#!/usr/bin/env bash
# Best-of-N reconstruction: run the general pipeline (CPU) on each SimFoundry seed's scene dir, then keep the scene
# that best matches the frame (g_select.py: settled scene vs SimFoundry's own stage-5 masks; references never read).
# Usage: g_best_of.sh <env_masks.npz> <out_dir> <scene_dir_seed0> <scene_dir_seed1> ... [-- <iou_bodies_json> <iou_ref_npz>]
# The optional IoU evaluation runs after the choice is made and is reported for every seed, so the choice can be checked.
# MV_MASKS=<w1_track_masks.py dir>, if set, is passed to g_pipeline.sh (multi-view fit, §8); seeds share stage 5, so
# one mask dir serves all of them.
set -euo pipefail
MASKS=$(realpath "$1"); OUT=$(realpath -m "$2"); shift 2
SCENES=(); while [[ $# -gt 0 && $1 != "--" ]]; do SCENES+=("$1"); shift; done
[[ ${1:-} == "--" ]] && shift
EVAL=("$@")
P=$(dirname "$(realpath "$0")")
mkdir -p "$OUT"
RUNS=(); NAMES=()
for k in "${!SCENES[@]}"; do
  bash "$P/g_pipeline.sh" "${SCENES[$k]}" "$MASKS" "$OUT/seed$k" "${EVAL[@]}" > "$OUT/seed$k.log" 2>&1
  RUNS+=("$OUT/seed$k"); NAMES+=("seed$k")
done
(cd "$P" && nice ~/miniconda3/envs/ie/bin/python g_select.py --runs "${RUNS[@]}" --labels "${NAMES[@]}" --out "$OUT/select") | tee "$OUT/select.log"

#!/usr/bin/env bash
# B5 RealVDeblur (rule in report.md, Dec 18): wait for the weights, run on scene.mp4 frames 449-469 under the GPU lock (native size,
# fallback 960x544 on failure), rebuild frame 459, then the clip-B variant run. Detached; log runs/b5/realvdeblur/run.log.
set -uo pipefail
ROOT=$(realpath "$(dirname "$(realpath "$0")")/.."); cd "$ROOT"
D=$ROOT/runs/b5/realvdeblur; W=$HOME/vla-recon/weights/realvdeblur; RV=$HOME/vla-recon/repos/RealVDeblur; PY=$HOME/miniforge3/envs/void/bin/python
until grep -q DLDONE runs/deblur/download.log; do pgrep -f "hf download" > /dev/null || { echo "download stopped without DLDONE"; exit 1; }; sleep 60; done
ARGS=(--input "$D/in" --wan_model_dir "$W/Wan2.1-T2V-1.3B" --checkpoint "$W/rbjin/realvdeblur_dmd.safetensors" --device cuda:0)
run() { (cd "$RV" && bash "$ROOT/probes/gpu_locked.sh" "$D/gpu_wait.log" nice "$PY" inference.py "${ARGS[@]}" "$@"); }
run --output "$D/out_native" > "$D/native.log" 2>&1; rc=$?; echo "native rc=$rc"
if [ $rc -eq 0 ]; then MODE=native; OUT=$D/out_native; else
  run --height 544 --width 960 --output "$D/out_fallback" > "$D/fallback.log" 2>&1; rc=$?; echo "fallback rc=$rc"; [ $rc -eq 0 ] || exit 1
  MODE=fallback; OUT=$D/out_fallback; fi
"$HOME/miniforge3/envs/simfoundry/bin/python" probes/b5_realvdeblur_post.py "$OUT" $MODE "$D/realvdeblur_f459.png" || exit 1
probes/b5_variant.sh realvdeblur459 "$D/realvdeblur_f459.png" runs/b5/clipB-realvdeblur459 > runs/b5/clipB-realvdeblur459.log 2>&1
echo "variant rc=$?"; echo B5RVDONE

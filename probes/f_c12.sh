#!/usr/bin/env bash
# c12: c11 + F9 (frame-0 robot-silhouette calibration, runs/fix/calib_sil/<scene>/calib.json; scenes without one are skipped)
# c10 (recon-fixes.md F4-F9): stereo + snap with F1 (--snap-scale depth) and --assembly plane, plain + assist, for the
# auto (F2) and by-eye bodies. Needs runs/a5/<scene> and runs/fix-<map>/<scene>/frames.txt from f_chain.sh. CPU only.
# Usage: f_c9.sh <episode_dir> <scene>
set -uo pipefail
EP=$(realpath "$1"); SC=$2; P=$(dirname "$(realpath "$0")"); cd "$P/.."
IE=~/miniconda3/envs/ie/bin/python; KP=~/vla-recon/droid/karlp; A5=runs/a5/$SC; MONO=runs/a5-recon/$SC/mjcf/scene_spec.json
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
for M in auto eye; do
  R=runs/fix-$M/$SC; [ -f $R/frames.txt ] || continue; [ -f runs/fix/calib_sil/$SC/calib.json ] || continue
  read OX OY <<< "$(sed -n 's/.*X=.*->\(o[0-9]*\|none\) Y=.*->\(o[0-9]*\|none\)$/\1 \2/p' $R/frames.txt | head -1)"
  [[ -z ${OX:-} || $OX == none || $OY == none ]] && continue
  grep -q "masks_ok=1" $R/frames.txt || continue
  nice $IE probes/d2c_stereo_spec.py --spec $MONO --stereo $A5/stereo --episode-dir $EP --karlp $KP \
    --objects "{\"$OX\":\"object\",\"$OY\":\"container\"}" --drop-unmasked --depth-scale 1.0 --snap-scale depth --assembly plane_rest_refit --cam2base-json runs/fix/calib_sil/$SC/calib.json \
    --out $R/stereo-f9 > $R/stereo-f9.log 2>&1 || { echo "c12 stereo failed" >> $R/frames.txt; continue; }
  read SX SY <<< "$($IE -c "import json;m=json.load(open('$R/stereo-f9/stereo_fit.json'))['body_renumbering'];print(m['$OX'],m['$OY'])")"
  for A in none weld; do
    nice $IE probes/d1_droid_replay.py --spec $R/stereo-f9/scene_spec.json --episode-dir $EP --karlp $KP --object $SX --container $SY \
      --scale none --cam2base-json runs/fix/calib_sil/$SC/calib.json --grip binary --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $A --no-video \
      --out $R/replay/c12_stereo_f9-$A > $R/replay/c12_stereo_f9-$A.log 2>&1 &
  done; wait
done

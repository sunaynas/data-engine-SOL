#!/usr/bin/env bash
# c13 = c11 scenes + F10 (--multiccd); c14 = c11 scenes + F10 + F11 (--grip recorded). recon-fixes.md, rule c1d5444. CPU only.
# Usage: f_c13.sh <episode_dir> <scene>   (reuses runs/fix-<map>/<scene>/stereo-refit; no scene is rebuilt)
set -uo pipefail
EP=$(realpath "$1"); SC=$2; P=$(dirname "$(realpath "$0")"); cd "$P/.."
IE=~/miniconda3/envs/ie/bin/python; KP=~/vla-recon/droid/karlp
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
for M in auto eye; do
  R=runs/fix-$M/$SC; [ -f $R/stereo-refit/scene_spec.json ] || { echo "$M $SC: no c11 scene"; continue; }
  read SX SY <<< "$($IE -c "import json;r=json.load(open('$R/replay/c11_stereo_refit-none/replay.json'));print(r['object'],r['container'])")"
  for A in none weld; do for C in c13 c14; do
    G=binary; [ $C = c14 ] && G=recorded
    nice $IE probes/d1_droid_replay.py --spec $R/stereo-refit/scene_spec.json --episode-dir $EP --karlp $KP --object $SX --container $SY \
      --scale none --grip $G --multiccd --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $A --no-video \
      --out $R/replay/${C}_stereo_refit-$A > $R/replay/${C}_stereo_refit-$A.log 2>&1 || echo "FAILED $M $SC $C $A"
  done & done; wait
done

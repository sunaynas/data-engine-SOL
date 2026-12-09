#!/usr/bin/env bash
# A5 c6: mono scene x s_K (a5_focal_fix.py), by-eye bodies, plain + assist -> runs/a5-eye/<scene>/replay/c6_mono_focal-<assist>
# Usage: a5_c6.sh <episode_dir> <scene>
set -uo pipefail
P=$(dirname "$(realpath "$0")"); cd "$P/.."
EP=$(realpath "$1"); SC=$2; IE=~/miniconda3/envs/ie/bin/python; R=runs/a5-eye/$SC
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
nice $IE probes/a5_focal_fix.py --scene-dir ~/vla-recon/repos/SimFoundry/Data/$SC --episode-dir $EP --karlp ~/vla-recon/droid/karlp \
  --robot-check runs/a5/$SC/mono/mono_check.json runs/a5/$SC/mono/da3/exports/npz/results.npz --out runs/a5/$SC/focal_fix.json > /dev/null || exit 2
SK=$($IE -c "import json;print(json.load(open('runs/a5/$SC/focal_fix.json'))['s_K'])")
read OX OY <<< "$(python3 -c "import json;e=json.load(open('runs/a5-select/eye_map.json'))['$SC'];print(e['X'],e['Y'])")"
mkdir -p $R/replay
for A in none weld; do
  nice $IE probes/d1_droid_replay.py --spec runs/a5-recon/$SC/mjcf/scene_spec.json --episode-dir $EP --karlp ~/vla-recon/droid/karlp \
    --object $OX --container $OY --scale $SK --grip binary --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 \
    --assist $A --no-video --out $R/replay/c6_mono_focal-$A > $R/replay/c6_mono_focal-$A.log 2>&1 &
done; wait
echo "c6 s_K=$SK X=$OX Y=$OY" >> $R/frames.txt

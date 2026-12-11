#!/usr/bin/env bash
# Robustness: replay one scene (by-eye map) with the moved object shifted 0.5 cm in 8 directions. Usage: f_robust.sh <episode> <scene> <subdir> <none|weld> <tag>
P=$(dirname "$(realpath "$0")"); cd "$P/.."; IE=~/miniconda3/envs/ie/bin/python; R=runs/fix-eye/$2
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
read SX SY <<< "$($IE -c "import json;f=json.load(open('$R/$3/stereo_fit.json'))['objects'];i={v['mask']:k for k,v in f.items()};print(i['object'],i['container'])")"
for a in 0 45 90 135 180 225 270 315; do
  S=$($IE -c "import math;print(f'{.005*math.cos(math.radians($a)):.5f} {.005*math.sin(math.radians($a)):.5f} 0')")
  nice $IE probes/d1_droid_replay.py --spec $R/$3/scene_spec.json --episode-dir ~/vla-recon/droid/$1 --karlp ~/vla-recon/droid/karlp --object $SX --container $SY --scale none \
    --grip binary --multiccd --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $4 --shift-object=" $S" --no-video --out runs/fix/robust/$5/$a > /dev/null 2>&1 &
  [ $(jobs -r | wc -l) -ge 4 ] && wait -n
done; wait
$IE -c "
import json
r=[json.load(open(f'runs/fix/robust/$5/{a}/replay.json'))['success'] for a in range(0,360,45)]; print('$5 robustness:',sum(r),'of',len(r),r)"

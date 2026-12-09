#!/usr/bin/env bash
# Reconstruction fixes F1-F3 (results/2026-12-11/recon-fixes.md, rules fixed Dec 9 before any code or result) on one
# reconstructed DROID episode. Writes runs/fix-<map>/<scene>/ for map = auto (F2 bodies) and eye (by-eye bodies, A5
# episodes only). Conditions, each plain and with --assist weld, same replay settings as A5:
#   c1_mono  mono s=1 | c7_mono_prior  mono x s_prior (F3) | c3_stereo  stereo + snap, free scale (A5)
#   c8_stereo_depthsnap  stereo + snap, depth scale only (F1) | measuring sticks: c2_mono_robotref, c4_stereo_robotref
# GPU steps (F2 SAM 3, F3 Qwen) go through gpu_locked.sh: lock, then check nobody else is on the card, then run.
# Usage: f_chain.sh <episode_dir> <scene> "<X noun>" "<Y noun>"   (needs runs/a5/<scene>/ from a5_chain.sh)
set -uo pipefail
EP=$(realpath "$1"); SC=$2; X=$3; Y=$4
P=$(dirname "$(realpath "$0")"); cd "$P/.."
IE=~/miniconda3/envs/ie/bin/python; SPY=~/miniforge3/envs/simfoundry/bin/python
SF=~/vla-recon/repos/SimFoundry; KP=~/vla-recon/droid/karlp; SD=$SF/Data/$SC
A5=runs/a5/$SC; MONO=runs/a5-recon/$SC/mjcf/scene_spec.json; MONOA=$(realpath $MONO); F=runs/fix/$SC; mkdir -p $F; FA=$(realpath $F)
git rev-parse HEAD > $F/git_sha.txt
[ -f $F/body_map.json ] || (cd $SF && $P/gpu_locked.sh $FA/gpu_waits.log $SPY $P/f_body_map.py --scene-dir $SD --spec $MONOA --x "$X" --y "$Y" --out $FA/body_map.json) > $F/body_map.log 2>&1
[ -f $F/size_prior.json ] || (cd $SF && $P/gpu_locked.sh $FA/gpu_waits.log $SPY $P/f_size_prior.py --scene-dir $SD --spec $MONOA --out $FA/size_prior.json) > $F/size_prior.log 2>&1
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
SPR=$($IE -c "import json;print(json.load(open('$F/size_prior.json'))['s_prior'])" 2>/dev/null || echo None)
SMO=$($IE -c "import json;print(json.load(open('$A5/mono/mono_check.json'))['scene_scale'])")
SST=$($IE -c "import json,numpy as np;f=json.load(open('$A5/stereo/stereo_check.json'))['frames'];print(round(1/np.mean([v['stereo_over_render_median'] for v in f.values()]),4))")
OK_MASKS=$($IE -c "import json;j=json.load(open('$A5/stereo/masks.json'));print(int(all(j[k]['status']=='ok' for k in ('object','container','table'))))")
for M in auto eye; do
  if [[ $M == auto ]]; then B=$($IE -c "import json;j=json.load(open('$F/body_map.json'));print(j['X'] or 'none', j['Y'] or 'none')" 2>/dev/null || echo "none none")
  else B=$($IE -c "import json;e=json.load(open('runs/a5-select/eye_map.json')).get('$SC');print((e or {}).get('X') or 'none',(e or {}).get('Y') or 'none')"); fi
  read OX OY <<< "$B"
  R=runs/fix-$M/$SC; mkdir -p $R/replay
  [[ $M == eye && $OX == none ]] && { echo "no by-eye map" > $R/frames.txt; continue; }
  { echo "map=$M X=$X->$OX Y=$Y->$OY"; echo "s_prior=$SPR s_mono_robotref=$SMO s_stereo_robotref=$SST masks_ok=$OK_MASKS"; } > $R/frames.txt
  [[ $OX == none || $OY == none ]] && continue
  rep() {  # rep <cond> <spec> <scale> <objbody> <contbody> <assist>
    nice $IE probes/d1_droid_replay.py --spec $2 --episode-dir $EP --karlp $KP --object $4 --container $5 --scale $3 \
      --grip binary --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $6 --no-video \
      --out $R/replay/$1-$6 > $R/replay/$1-$6.log 2>&1; }
  for A in none weld; do
    rep c1_mono $MONO none $OX $OY $A & rep c2_mono_robotref $MONO $SMO $OX $OY $A &
    [[ $SPR != None ]] && rep c7_mono_prior $MONO $SPR $OX $OY $A &
  done; wait
  STEREO_OK=0
  if [[ $OK_MASKS == 1 ]]; then
    for v in snap:1.0:free robotref:$SST:free depthsnap:1.0:depth; do IFS=: read n ds ss <<< "$v"
      nice $IE probes/d2c_stereo_spec.py --spec $MONO --stereo $A5/stereo --episode-dir $EP --karlp $KP \
        --objects "{\"$OX\":\"object\",\"$OY\":\"container\"}" --drop-unmasked --depth-scale $ds --snap-scale $ss --out $R/stereo-$n > $R/stereo-$n.log 2>&1
    done
    [ -f $R/stereo-snap/scene_spec.json ] && [ -f $R/stereo-robotref/scene_spec.json ] && [ -f $R/stereo-depthsnap/scene_spec.json ] && STEREO_OK=1
  fi
  echo "stereo_ok=$STEREO_OK" >> $R/frames.txt
  if [[ $STEREO_OK == 1 ]]; then
    read SX SY <<< "$($IE -c "import json;m=json.load(open('$R/stereo-snap/stereo_fit.json'))['body_renumbering'];print(m['$OX'],m['$OY'])")"
    for A in none weld; do
      rep c3_stereo $R/stereo-snap/scene_spec.json none $SX $SY $A &
      rep c4_stereo_robotref $R/stereo-robotref/scene_spec.json none $SX $SY $A &
      rep c8_stereo_depthsnap $R/stereo-depthsnap/scene_spec.json none $SX $SY $A &
    done; wait
  fi
  echo "$(date '+%F %T') done" >> $R/frames.txt
done

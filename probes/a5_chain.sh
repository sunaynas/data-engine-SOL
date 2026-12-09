#!/usr/bin/env bash
# A5: one reconstructed DROID episode -> the 5 replay conditions, each plain and with the assist (rules fixed
# 2026-12-08 before any A5 replay; written in the report §A5):
#   body mapping   moved object X / container Y (instruction nouns) -> the scene body whose label equals the noun
#                  (case-insensitive); else the first body (stage-5 order) whose label shares the noun's last word;
#                  none -> that episode's conditions are "not run (no body)", counted.
#   k_g            first step with action/gripper_position > 0.5 (as A2); robot frames = k_g and k_g + 13
#   stereo         d2a (FoundationStereo, ZED baseline 0.12 m) on frames 0, k_g, k_g+13; SAM 3 masks of X, Y, table
#                  (a5_stereo_masks.py); d2c snap (objects without a mask removed and listed)
#   robot-ref      stereo: s = 1 / mean over the 2 robot frames of median(stereo / rendered robot depth) (d2b), as A2;
#                  mono: a2_mono_depth.py (DA3 on frames 0, k_g, k_g+13 together) -> scene scale
#   conditions     1 mono s=1 | 2 mono x robot-ref scale | 3 stereo + snap | 4 stereo + snap, depth x robot-ref |
#                  5 stereo + snap, --scale grasp (demo-calibrated; upper bound)
#   replay         §4b jaw 40 N per pad, --arm-gravcomp, binary grip, --mount-roll 45 (A1 fix), colliders = the scene's
#                  SimFoundry CoACD hulls (as every DROID replay so far), --assist none and weld; no video
# Usage: a5_chain.sh <episode_dir> <scene_name> "<X>" "<Y>"     (after a5_recon.sh; writes runs/a5/<scene>/)
# Optional env: A5_R=<out dir>, A5_BODIES="oX oY" (bodies mapped by eye instead of the rule; see a5_chain_eye.sh)
set -uo pipefail
EP=$(realpath "$1"); SCENE=$2; X=$3; Y=$4
P=$(dirname "$(realpath "$0")"); cd "$P/.."
R=${A5_R:-runs/a5/$SCENE}; mkdir -p $R; RA=$(realpath $R)   # A5_R: other output dir (by-eye mapping run)
IE=~/miniconda3/envs/ie/bin/python; SPY=~/miniforge3/envs/simfoundry/bin/python
SF=~/vla-recon/repos/SimFoundry; KP=~/vla-recon/droid/karlp
MONO=runs/a5-recon/$SCENE/mjcf/scene_spec.json
git rev-parse HEAD > $R/git_sha.txt
KG=$($IE -c "import h5py,numpy as np;g=h5py.File('$EP/trajectory.h5')['action/gripper_position'][:];print(int(np.argmax(g>0.5)))")
K2=$((KG + 13)); echo "k_g=$KG frames 0,$KG,$K2" > $R/frames.txt
map() {  # map <spec> -> "oX oY" or "none"
  $IE - "$1" "$X" "$Y" <<'EOF'
import json, sys
objs = json.load(open(sys.argv[1]))["objects"]
labs = [o["label"].lower() for o in objs]
def find(n):
    n = n.lower()
    if n in labs:
        return f"o{labs.index(n)}"
    for i, l in enumerate(labs):
        if n.split()[-1] in l.split():
            return f"o{i}"
    return None
a, b = find(sys.argv[2]), find(sys.argv[3])
print(f"{a} {b}" if a and b and a != b else "none")
EOF
}
read OX OY <<< "$(map $MONO)"; echo "mono: X=$X->$OX Y=$Y->$OY" >> $R/frames.txt
if [[ -n ${A5_BODIES:-} ]]; then  # by-eye body mapping (report §A5 deviation): "oX oY" in the mono scene
  read OX OY <<< "$A5_BODIES"; echo "by-eye mapping overrides: X->$OX Y->$OY" >> $R/frames.txt
fi
# --- GPU: stereo depth, masks, mono depth
[ -f $R/stereo/depth_000.npy ] || (cd $SF && $P/gpu_job.sh d2a $RA $SPY $P/d2a_stereo_depth.py --episode-dir $EP --karlp $KP --frames 0,$KG,$K2 --out $RA/stereo)
[ -f $R/stereo/masks.npz ] || (cd $SF && $P/gpu_job.sh masks $RA $SPY $P/a5_stereo_masks.py --stereo $RA/stereo --object "$X" --container "$Y")
[ -f $R/mono/da3/exports/npz/results.npz ] || (cd $SF && $P/gpu_job.sh mono_da3 $RA $SPY $P/a2_mono_depth.py --mode da3 --episode-dir $EP --scene-dir $SF/Data/$SCENE --out $RA/mono)
# --- CPU: robot checks, scales, stereo scenes
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
nice $IE probes/d2b_stereo_check.py --episode-dir $EP --karlp $KP --stereo $R/stereo --frames $KG,$K2 > $R/d2b.log 2>&1
nice $IE probes/a2_mono_depth.py --mode compare --episode-dir $EP --scene-dir $SF/Data/$SCENE --out $R/mono > $R/mono_compare.log 2>&1
SST=$($IE -c "import json,numpy as np;f=json.load(open('$R/stereo/stereo_check.json'))['frames'];print(round(1/np.mean([v['stereo_over_render_median'] for v in f.values()]),4))")
SMO=$($IE -c "import json;print(json.load(open('$R/mono/mono_check.json'))['scene_scale'])")
echo "s_stereo_robotref=$SST s_mono_scene=$SMO" >> $R/frames.txt
OK_MASKS=$($IE -c "import json;j=json.load(open('$R/stereo/masks.json'));print(int(all(j[k]['status']=='ok' for k in ('object','container','table'))))")
STEREO_OK=0
if [[ $OK_MASKS == 1 && $OX != none ]]; then
  for v in snap:1.0 robotref:$SST; do n=${v%%:*}; ds=${v#*:}
    nice $IE probes/d2c_stereo_spec.py --spec $MONO --stereo $R/stereo --episode-dir $EP --karlp $KP \
      --objects "{\"$OX\":\"object\",\"$OY\":\"container\"}" --drop-unmasked --depth-scale $ds --out $R/stereo-$n > $R/stereo-$n.log 2>&1
  done
  [ -f $R/stereo-snap/scene_spec.json ] && [ -f $R/stereo-robotref/scene_spec.json ] && STEREO_OK=1
fi
echo "stereo_ok=$STEREO_OK masks_ok=$OK_MASKS" >> $R/frames.txt
# --- replays
rep() {  # rep <cond> <spec> <scale> <objbody> <contbody> <assist>
  nice $IE probes/d1_droid_replay.py --spec $2 --episode-dir $EP --karlp $KP --object $4 --container $5 --scale $3 \
    --grip binary --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $6 --no-video \
    --out $R/replay/$1-$6 > $R/replay/$1-$6.log 2>&1
}
mkdir -p $R/replay
if [[ $OX != none ]]; then
  for A in none weld; do rep c1_mono $MONO none $OX $OY $A & rep c2_mono_robotref $MONO $SMO $OX $OY $A & done; wait
fi
if [[ $STEREO_OK == 1 ]]; then   # after --drop-unmasked the two bodies are o0, o1 in their original index order
  read SX SY <<< "$($IE -c "import json;m=json.load(open('$R/stereo-snap/stereo_fit.json'))['body_renumbering'];print(m['$OX'],m['$OY'])")"
  for A in none weld; do
    rep c3_stereo $R/stereo-snap/scene_spec.json none $SX $SY $A &
    rep c4_stereo_robotref $R/stereo-robotref/scene_spec.json none $SX $SY $A &
    rep c5_demo $R/stereo-snap/scene_spec.json grasp $SX $SY $A &
  done; wait
fi
echo "$(date '+%F %T') chain done" >> $R/frames.txt

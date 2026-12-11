#!/usr/bin/env bash
# Replay one scene variant with the c13 settings (F10 multiccd, binary grip), plain + assist, both maps. CPU only.
# Usage: f_cond.sh <cond name> <scene subdir under runs/fix-<map>/<scene>/> [extra d1_droid_replay args; {SC} = scene]
set -uo pipefail
C=$1; SUB=$2; shift 2; P=$(dirname "$(realpath "$0")"); cd "$P/.."
IE=~/miniconda3/envs/ie/bin/python; KP=~/vla-recon/droid/karlp
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
while IFS=$'\t' read -r ep SC x y; do
  EP=~/vla-recon/droid/$ep; [ -d "$EP" ] || EP=$(ls -d ~/vla-recon/droid/*${ep}* | head -1)
  for M in ${MAPS:-eye auto}; do R=runs/fix-$M/$SC; [ -f $R/$SUB/scene_spec.json ] || { echo "$M $SC: no scene (counts as failure)"; continue; }
    read SX SY <<< "$($IE -c "import json;f=json.load(open('$R/$SUB/stereo_fit.json'))['objects'];i={v['mask']:k for k,v in f.items()};print(i['object'],i['container'])")"
    for A in none weld; do
      nice $IE probes/d1_droid_replay.py --spec $R/$SUB/scene_spec.json --episode-dir $EP --karlp $KP --object $SX --container $SY \
        --scale none --grip binary --multiccd --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $A --no-video "${@//\{SC\}/$SC}" \
        --out $R/replay/$C-$A > $R/replay/$C-$A.log 2>&1 < /dev/null || echo "FAILED $M $SC $C $A" &
    done; done; wait
done < runs/a5-select/recon_queue.txt
$IE - $C <<'PY'
import json,glob,sys,numpy as np
C=sys.argv[1]
for M in ('eye','auto'):
    n={'none':0,'weld':0}
    for p in sorted(glob.glob(f'runs/fix-{M}/*/replay/{C}-*/replay.json')):
        r=json.load(open(p)); q=p.split('/'); A=q[4].rsplit('-',1)[1]; n[A]+=r['success']; lo,hi=map(np.array,r['container_box_world_m']); e=np.array(r['object_final_com_world_m'])
        miss=100*np.linalg.norm(np.maximum(0,np.maximum(lo[:2]-e[:2],e[:2]-hi[:2])))
        print(M,q[2][3:26],A,'SUCCESS' if r['success'] else '-','lift',round(100*r['object_max_lift_m'],1),'cm | lands',round(miss,1),'cm outside, z above box top',round(100*(e[2]-hi[2]),1),'| both-finger substeps',(r['grip_force_N'] or {}).get('n_substeps_both_fingers_touching',0),'| settle',r['settle_displacement_m'],'| eng',r['grasp_assist']['engaged_step'])
    print(f'== {C} {M}: plain {n["none"]} of 8, assist {n["weld"]} of 8')
PY

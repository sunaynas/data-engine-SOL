#!/usr/bin/env bash
# Videos of the c17 replays (by-eye map, plain and assist), exactly the f_cond.sh settings but with video on. CPU only.
P=$(dirname "$(realpath "$0")"); cd "$P/.."; IE=~/miniconda3/envs/ie/bin/python; KP=~/vla-recon/droid/karlp
export MUJOCO_GL=egl __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json MUJOCO_EGL_DEVICE_ID=1 OMP_NUM_THREADS=2
while IFS=$'\t' read -r ep SC x y; do
  EP=~/vla-recon/droid/$ep; [ -d "$EP" ] || EP=$(ls -d ~/vla-recon/droid/*${ep}* | head -1); R=runs/fix-eye/$SC/stereo-thin
  [ -f $R/scene_spec.json ] || { echo "$SC: no scene"; continue; }
  read SX SY <<< "$($IE -c "import json;f=json.load(open('$R/stereo_fit.json'))['objects'];i={v['mask']:k for k,v in f.items()};print(i['object'],i['container'])")"
  for A in none weld; do
    nice $IE probes/d1_droid_replay.py --spec $R/scene_spec.json --episode-dir $EP --karlp $KP --object $SX --container $SY --scale none \
      --grip binary --multiccd --gripper parallel --pj-force 40 --arm-gravcomp --mount-roll 45 --assist $A --out runs/fix/videos_c17/${SC#a5_}-$A > runs/fix/videos_c17/${SC#a5_}-$A.log 2>&1 < /dev/null &
  done
done < runs/a5-select/recon_queue.txt; wait; echo VIDDONE

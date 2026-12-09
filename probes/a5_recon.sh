#!/usr/bin/env bash
# A5: one DROID episode -> SimFoundry scene with the Dec 4 general settings ($0: FLUX + Qwen, SPEND_CAP=0; invented-
# object rule 0.15 with s6_upsample.include_invalid=false; seed 0 only) -> MuJoCo spec (r1_build_mjcf.py; hull
# colliders are applied later by the replay conditions).
# Input frame: frame 0 of the first 1 s of the KarlP-calibrated camera (as Nov 23 §5a: before the arm enters).
# Object list: one fixed Qwen3-VL prompt (g_object_list.py) PLUS the two nouns of the episode's instruction (a
# per-episode input, recorded in <run>/frame.txt). Floor categories / threshold: SimFoundry defaults.
# Usage: a5_recon.sh <episode_dir> <scene_name> <run_dir> "<object noun>" "<container noun>"
set -euo pipefail
EP=$(realpath "$1"); SCENE=$2; RUN=$(realpath -m "$3"); X=$4; Y=$5
P=$(dirname "$(realpath "$0")")
SF=~/vla-recon/repos/SimFoundry
SPY=~/miniforge3/envs/simfoundry/bin/python
mkdir -p "$RUN"
UUID=$(python3 -c "import json,glob;print(json.load(open(glob.glob('$EP/metadata_*.json')[0]))['uuid'])")
SERIAL=$(python3 -c "import json;e=json.load(open('$HOME/vla-recon/droid/karlp/cam2base_extrinsics.json'))['$UUID'];print([k for k in e if k.isdigit()][0])")
VIDEO="$EP/first1s_$SERIAL.mp4"
[[ -f $VIDEO ]] || ffmpeg -loglevel error -y -i "$EP/recordings/MP4/$SERIAL.mp4" -t 1 -c:v libx264 -crf 12 "$VIDEO"
export SCENE VIDEO SEGMENTER=sam3 SPEND_CAP=0 SIMFOUNDRY_VLM_BACKEND=qwen3vl SIMFOUNDRY_QWEN_MAX_GPU_GIB=2 \
  SIMFOUNDRY_FLUX_OFFLOAD=group SIMFOUNDRY_FLUX_OFFLOAD_TYPE=leaf_level
COMMON=(seed=0 s3_ground.img_idx=0 s5_scene.removal_model=flux s6_upsample.model=flux
        s5_scene.min_valid_pixel_prop=0.15 s6_upsample.include_invalid=false)
stages() {
  local ids=$1; shift
  for s in $ids; do
    "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
    bash "$P/a_recon_stages.sh" "$RUN" "$s" "${COMMON[@]}" "$@"
    local last; last=$(tail -1 "$RUN/stages.tsv")
    [[ $last == *"stage=$s rc=0"* ]] || { echo "stage failed: $last" >&2; exit 1; }
  done
}
FROM=${FROM:-1b}
if [[ $FROM == 1b ]]; then
  stages "1b 2 3 4"
  FRAME=$(ls "$SF/Data/$SCENE/s1_video/frames_subsampled_15/"*.png | sort | head -1)
  cd "$SF"
  "$P/gpu_wait.sh" "$RUN/gpu_waits.log"
  "$P/gpu_locked.sh" "$RUN/gpu_waits.log" nice -n 10 $SPY "$P/g_object_list.py" --image "$FRAME" --out "$RUN/object_list" > "$RUN/object_list.log" 2>&1
  cd - > /dev/null
  FC=$(python3 - "$RUN/object_list/object_list.json" "$X" "$Y" <<'EOF'
import json, sys
names = json.load(open(sys.argv[1]))["names"] if "names" in json.load(open(sys.argv[1])) else \
    json.load(open(sys.argv[1]))["hydra_override"].split("=[", 1)[1].rstrip("]").split(",")
names = [n.strip() for n in names if n.strip()]
for n in sys.argv[2:]:
    if n.lower() not in [m.lower() for m in names]:
        names.append(n)
print("s5_scene.force_categories=[" + ",".join(names) + "]")
EOF
)
  printf "frame %s\n%s\ninstruction nouns: %s | %s\n" "$FRAME" "$FC" "$X" "$Y" | tee "$RUN/frame.txt"
else
  FC=$(sed -n 2p "$RUN/frame.txt")
fi
case $FROM in 1b|5) XFORMERS_IGNORE_FLASH_VERSION_CHECK=1 stages "5 6" "$FC" ;; 6) XFORMERS_IGNORE_FLASH_VERSION_CHECK=1 stages "6" "$FC" ;; esac
stages "7 8 10 11 12" "$FC"
nice ~/miniconda3/envs/ie/bin/python "$P/r1_build_mjcf.py" --scene-dir "$SF/Data/$SCENE" --out "$RUN/mjcf" > "$RUN/mjcf.log" 2>&1
echo "done $SCENE"

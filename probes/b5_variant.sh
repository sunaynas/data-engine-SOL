#!/usr/bin/env bash
# B5: clip B with its chosen frame (subsampled index 3 = frame_0460.png) replaced by another image (a sharper frame or a
# deblurred one), then stage 2 (DA3 on the 15 frames) and g_clip.sh with that frame pinned (IMG_IDX=3).
# Usage: b5_variant.sh <name> <image.png> <run_dir>
set -euo pipefail
NAME=$1; IMG=$(realpath "$2"); RUN=$(realpath -m "$3")
P=$(dirname "$(realpath "$0")")
D=~/vla-recon/repos/SimFoundry/Data
S=clipB_$NAME
mkdir -p "$RUN"
if [ ! -d $D/$S ]; then
  mkdir $D/$S && cp -a $D/clip_B_room/s1_video $D/$S/
  cp "$IMG" $D/$S/s1_video/frames_subsampled_15/frame_0460.png
fi
echo "frame index 3 (frame_0460.png) <- $IMG  md5 $(md5sum < "$IMG" | cut -c1-32)" > "$RUN/substitution.txt"
export SCENE=$S VIDEO=$D/clip_B_room/s1_video/video/$(ls $D/clip_B_room/s1_video/video | head -1)
"$P/gpu_wait.sh" "$RUN/gpu_waits.log"
bash "$P/a_recon_stages.sh" "$RUN" "2"
tail -1 "$RUN/stages.tsv" | grep -q "rc=0" || { echo "stage 2 failed"; exit 1; }
IMG_IDX=3 bash "$P/g_clip.sh" $S "$VIDEO" "$RUN"

#!/usr/bin/env bash
# Rebuild every c11-able scene with extra d2c flags. Usage: f_scene.sh <subdir> [flags; {SC} = scene]   (CPU)
SUB=$1; shift; P=$(dirname "$(realpath "$0")"); cd "$P/.."; IE=~/miniconda3/envs/ie/bin/python; export OMP_NUM_THREADS=2
while IFS=$'\t' read -r ep sc x y; do for M in eye auto; do R=runs/fix-$M/$sc; [ -f $R/stereo-refit/scene_spec.json ] || continue
  d=~/vla-recon/droid/$ep; [ -d $d ] || d=$(ls -d ~/vla-recon/droid/*$ep*|head -1)
  read OX OY <<< "$(sed -n 's/.*X=.*->\(o[0-9]*\|none\) Y=.*->\(o[0-9]*\|none\)$/\1 \2/p' $R/frames.txt | head -1)"
  nice $IE probes/d2c_stereo_spec.py --spec runs/a5-recon/$sc/mjcf/scene_spec.json --stereo runs/a5/$sc/stereo --episode-dir $d --karlp ~/vla-recon/droid/karlp \
    --drop-unmasked --depth-scale 1.0 --snap-scale depth --assembly plane_rest_refit --objects "{\"$OX\":\"object\",\"$OY\":\"container\"}" "${@//\{SC\}/$sc}" \
    --out $R/$SUB > $R/$SUB.log 2>&1 || { echo "FAIL $M $sc"; tail -3 $R/$SUB.log; } &
done; wait; done < runs/a5-select/recon_queue.txt

#!/usr/bin/env bash
# Release check R1 inputs (recon-fixes.md, rule fd6cfa9): stereo depth + SAM 3 robot mask at the release step. GPU.
P=$(dirname "$(realpath "$0")"); cd "$P/.."; ROOT=$(pwd)
SPY=~/miniforge3/envs/simfoundry/bin/python; SF=~/vla-recon/repos/SimFoundry; KP=~/vla-recon/droid/karlp
while read SC REL; do
  EP=~/vla-recon/droid/${SC#a5_}; SER=$(python3 -c "import json;print(json.load(open('runs/a5/$SC/stereo/stereo.json'))['serial'])")
  (cd $SF && $SPY $P/d2a_stereo_depth.py --episode-dir $EP --karlp $KP --frames $REL --out $ROOT/runs/fix/release_stereo/$SC) || echo "d2a FAIL $SC"
  (cd $SF && $SPY $P/f_robot_masks.py --episode-dir $EP --serial $SER --steps $REL --out $ROOT/runs/fix/robot_masks/$SC) || echo "masks FAIL $SC"
done <<LIST
a5_GuptaLab_2023-05-19_105941 92
a5_GuptaLab_2023-05-19_110238 94
a5_IRIS_2023-04-27_141413 261
a5_AUTOLab_2023-07-21_123845 98
a5_AUTOLab_2023-07-21_124655 88
LIST

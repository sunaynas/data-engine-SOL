#!/usr/bin/env bash
# A5 deviation (report §A5): rerun the chain's CPU part with the moved object / container chosen by eye
# (runs/a5-select/eye_map.json: scene -> {"X": "oN", "Y": "oM", "note": ...}), reusing the official run's GPU outputs
# (stereo depth, SAM 3 masks with the instruction's nouns, DA3). Writes runs/a5-eye/<scene>/.
# Usage: a5_chain_eye.sh <episode_dir> <scene> "<X noun>" "<Y noun>"
set -uo pipefail
P=$(dirname "$(realpath "$0")"); cd "$P/.."
SCENE=$2; O=runs/a5/$SCENE; R=runs/a5-eye/$SCENE
B=$(python3 -c "import json,sys;m=json.load(open('runs/a5-select/eye_map.json'));e=m.get('$SCENE');print(f\"{e['X']} {e['Y']}\" if e else '')")
[[ -z $B ]] && { echo "no by-eye mapping for $SCENE"; exit 3; }
[[ -f $O/stereo/masks.npz && -f $O/mono/da3/exports/npz/results.npz ]] || { echo "official run incomplete"; exit 4; }
mkdir -p $R; for d in stereo mono; do [ -e $R/$d ] || cp -r $O/$d $R/$d; done
A5_R=$R A5_BODIES="$B" bash "$P/a5_chain.sh" "$@"
bash "$P/a5_c6.sh" "$1" "$SCENE"

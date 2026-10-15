#!/usr/bin/env bash
# Fetch the RoboCasa asset banks matching the env's default obj_registries=("objaverse","lightwheel").
# Same Box zips and target folders as robocasa/scripts/download_kitchen_assets.py (DOWNLOAD_ASSET_REGISTRY),
# minus its interactive prompt. Skips objs_aigen (5.77 GB) and tex_generative (1.18 GB) on purpose.
set -euo pipefail
RC="${1:-$(dirname "$0")/../third_party/robocasa}/robocasa"
LINKS="$RC/models/assets/box_links/box_links_assets.json"
fetch() {  # <box_links key> <target folder relative to robocasa/>
  local key="$1" folder="$RC/$2"
  local shared; shared=$(python3 -c "import json,sys;print(json.load(open('$LINKS'))['$key'])")
  local url="${shared%%/s/*}/shared/static/${shared##*/}.zip"
  local dir; dir=$(dirname "$folder"); mkdir -p "$dir"
  local zip="$dir/$(basename "$folder").zip"
  echo "[$key] $url -> $folder"
  curl -L --fail --retry 3 -sS -o "$zip" "$url"
  unzip -q -o "$zip" -d "$dir" && rm "$zip"
  echo "[$key] done"
}
fetch textures            models/assets/textures &
fetch fixtures_lightwheel models/assets/fixtures &
fetch objaverse           models/assets/objects/objaverse &
fetch objects_lightwheel  models/assets/objects/lightwheel &
wait

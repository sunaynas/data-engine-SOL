#!/usr/bin/env bash
# Reproducible install of the sim env `ie` (S1 / M0). Pins and traps: docs/environment.md.
# Usage: bash env/install.sh            (from the repo root; no sudo, conda only)
set -euo pipefail
cd "$(dirname "$0")/.."

ROBOSUITE_SHA=5ce6643f3092639d08f7b0f90ed1c6a84f50552c   # master, 2026-07-11
ROBOCASA_SHA=4f8a2980def75a55dff96b990745b83540425f09    # main, v1.0.1
ENV=ie

source "$(conda info --base)/etc/profile.d/conda.sh"
conda env list | grep -q "^$ENV " || conda create -y -n "$ENV" python=3.11
conda activate "$ENV"
PIP="nice -n 10 pip install --progress-bar off"

# 0. upstream sources at pinned SHAs (third_party/ is gitignored)
mkdir -p third_party
[ -d third_party/robosuite ] || git clone -q https://github.com/ARISE-Initiative/robosuite.git third_party/robosuite
[ -d third_party/robocasa ]  || git clone -q https://github.com/robocasa/robocasa.git third_party/robocasa
git -C third_party/robosuite checkout -q "$ROBOSUITE_SHA"
git -C third_party/robocasa checkout -q "$ROBOCASA_SHA"

# 1. robocasa's hard-asserted pins first, so robosuite's open ranges resolve to them
$PIP numpy==2.2.5 numba==0.61.2 scipy==1.15.3 mujoco==3.3.1

# 2. robosuite from git master (PyPI 1.5.2 reports the same __version__ but lacks RoboCasa support)
$PIP -e third_party/robosuite

# 3. robocasa without its == pins, then its remaining requirements by hand (setup.py install_requires)
$PIP -e third_party/robocasa --no-deps
$PIP pygame Pillow opencv-python pyyaml pynput tqdm termcolor imageio h5py lxml hidapi gymnasium
# DEFERRED until S4 (dataset recording): lerobot==0.3.3 (pulls torch, ~5 GB) and tianshou==0.4.10
# (only used by robocasa/scripts/bench_speed.py). `import robocasa` does not need either.

# 4. probe-only extras
$PIP trimesh ompl

# 5. robocasa macros (writes robocasa/macros_private.py)
python -m robocasa.scripts.setup_macros

# 6. assets: env/fetch_robocasa_assets.sh (tex, fixtures_lw, objs_objaverse, objs_lw; ~4 GB)

# record what was installed
python - <<'EOF'
import robosuite, robocasa, mujoco, numpy
print("robosuite", robosuite.__version__, "robocasa", robocasa.__version__,
      "mujoco", mujoco.__version__, "numpy", numpy.__version__)
EOF
pip freeze > env/pip-freeze-ie.txt
git -C third_party/robosuite rev-parse HEAD > env/robosuite.sha
git -C third_party/robocasa rev-parse HEAD > env/robocasa.sha

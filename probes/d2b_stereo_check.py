"""D2b: check DROID stereo depth (d2a) against the robot, which is metric by construction.

Renders robosuite's Panda + Robotiq85 at the recorded joints of each frame through the KarlP camera (as in d0) at the
stereo depth resolution, and compares MuJoCo's rendered depth with the stereo depth on the robot's visible pixels
(eroded by 3 px to stay off silhouette edges). A baseline or calibration error shows up as a median ratio != 1.
MuJoCo/robosuite only.
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import sys
from pathlib import Path

import h5py
import mujoco
import numpy as np
from scipy.ndimage import binary_erosion

sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import arm_qadr, build, cam2base_matrix  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", required=True, type=Path)
    ap.add_argument("--karlp", required=True, type=Path)
    ap.add_argument("--stereo", required=True, type=Path, help="d2a output dir")
    ap.add_argument("--frames", default="57,70")
    args = ap.parse_args()
    meta = json.loads(next(args.episode_dir.glob("metadata_*.json")).read_text())
    st = json.loads((args.stereo / "stereo.json").read_text())
    ext = json.loads((args.karlp / "cam2base_extrinsics.json").read_text())[meta["uuid"]]
    serial = st["serial"]
    fx, cx, fy, cy = st["K_full"]
    s = st["scale"]
    d0 = np.load(args.stereo / f"depth_{int(args.frames.split(',')[0]):03d}.npy")
    H, W = d0.shape
    m = build(cam2base_matrix(np.asarray(ext[serial])), [fx * s, cx * s, fy * s, cy * s], W, H)
    d = mujoco.MjData(m)
    qa, _ = arm_qadr(m)
    q = h5py.File(args.episode_dir / "trajectory.h5")["observation/robot_state/joint_positions"][:]
    r = mujoco.Renderer(m, H, W)
    rows = {}
    for k in [int(x) for x in args.frames.split(",")]:
        d.qpos[qa] = q[k]
        mujoco.mj_forward(m, d)
        r.enable_segmentation_rendering()
        r.update_scene(d, camera="ext")
        seg = r.render()
        r.disable_segmentation_rendering()
        r.enable_depth_rendering()
        r.update_scene(d, camera="ext")
        zr = r.render().copy()
        r.disable_depth_rendering()
        # robot geoms only (no sites); skip the long guide cylinders, which are sites and not in the seg render
        mask = binary_erosion((seg[..., 0] >= 0) & (seg[..., 1] == int(mujoco.mjtObj.mjOBJ_GEOM)), iterations=3)
        zs = np.load(args.stereo / f"depth_{k:03d}.npy")
        ok = mask & (zs > 0)
        ratio = zs[ok] / zr[ok]
        rows[k] = {"robot_px": int(mask.sum()), "compared_px": int(ok.sum()),
                   "stereo_over_render_median": round(float(np.median(ratio)), 4),
                   "stereo_over_render_iqr": [round(float(np.percentile(ratio, 25)), 4), round(float(np.percentile(ratio, 75)), 4)],
                   "abs_err_median_m": round(float(np.median(np.abs(zs[ok] - zr[ok]))), 4),
                   "render_depth_median_m": round(float(np.median(zr[ok])), 4)}
    res = {"baseline_m": st["baseline_m"], "karlp_quality": ext.get("quality_metric"), "frames": rows}
    (args.stereo / "stereo_check.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

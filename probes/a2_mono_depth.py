"""A2: SimFoundry's monocular depth (Depth Anything 3, DA3NESTED-GIANT-LARGE-1.1, res 448, single pass, as
simfoundry/pipeline/depth_backends.py) checked against the robot, and the robot-referenced scale for a monocular scene.

Rule (fixed before running; report §A2):
  frames = 0, k_g, k_g + 13 (k_g = first action/gripper_position > 0.5), all in ONE DA3 call so they share a scale.
  robot check: rendered robot depth (robosuite Panda + Robotiq85 at the recorded joints, KarlP camera, at DA3's
    resolution) vs DA3 depth on the robot's pixels (sim mask eroded 3 px, as d2b_stereo_check.py).
  s_robot = median(render / DA3) over the robot pixels of k_g and k_g + 13 (pooled).
  k_link  = median over frame-0 pixels of (this run's frame-0 depth / the scene's own stage-2 DA3 frame-0 depth), so the
            correction applies to the existing SimFoundry scene. Scene scale = s_robot * k_link (d1 --scale <number>).
Modes: --mode da3 (simfoundry env, GPU) writes <out>/da3/...; --mode compare (ie env, CPU) writes <out>/mono_check.json.
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
import argparse
import json
import sys
from pathlib import Path

import numpy as np


def frames_for(ep):
    import h5py
    g = h5py.File(ep / "trajectory.h5")["action/gripper_position"][:]
    k = int(np.argmax(g > 0.5))
    return [0, k, k + 13]


def serial_of(ep, karlp):
    meta = json.loads(next(ep.glob("metadata_*.json")).read_text())
    e = json.loads((karlp / "cam2base_extrinsics.json").read_text())[meta["uuid"]]
    return meta["uuid"], next(k for k in e if k.isdigit()), e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["da3", "compare"], required=True)
    ap.add_argument("--episode-dir", type=Path, required=True)
    ap.add_argument("--karlp", type=Path, default=Path.home() / "vla-recon/droid/karlp")
    ap.add_argument("--scene-dir", type=Path, required=True, help="SimFoundry Data/<scene> of the monocular scene")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    uuid, serial, ext = serial_of(a.episode_dir, a.karlp)
    ks = frames_for(a.episode_dir)
    if a.mode == "da3":
        import imageio
        from PIL import Image
        fd = a.out / "frames"
        fd.mkdir(exist_ok=True)
        r = imageio.get_reader(a.episode_dir / "recordings/MP4" / f"{serial}.mp4", "ffmpeg")
        for i, k in enumerate(ks):
            Image.fromarray(r.get_data(k)).save(fd / f"{i:02d}_step{k:03d}.png")
        import pycolmap  # noqa: F401  (SimFoundry imports it before torch)
        from simfoundry.models.depth_anything_v3 import DepthAnythingV3
        paths = sorted(str(p) for p in fd.glob("*.png"))
        da = DepthAnythingV3(model_name="DA3NESTED-GIANT-LARGE-1.1", device="cuda")
        da.infer(paths, str(a.out / "da3"), resolution=448, extrinsics=None, intrinsics=None, include_mesh=False,
                 include_gs=False, include_gs_video=False, include_colmap=False)
        (a.out / "frames.json").write_text(json.dumps({"steps": ks, "paths": paths}))
        return

    import h5py
    import mujoco
    from scipy.ndimage import binary_erosion
    sys.path.insert(0, str(Path(__file__).parent))
    from d0_droid_calib_check import arm_qadr, build, cam2base_matrix
    z = np.load(a.out / "da3/exports/npz/results.npz")
    D = z["depth"]
    _, H, W = D.shape
    intr = json.loads((a.karlp / "intrinsics.json").read_text())[uuid][serial]
    fx, cx, fy, cy = intr["cameraMatrix"]
    sx, sy = W / intr["width"], H / intr["height"]
    m = build(cam2base_matrix(np.asarray(ext[serial])), [fx * sx, cx * sx, fy * sy, cy * sy], W, H)
    d = mujoco.MjData(m)
    qa, _ = arm_qadr(m)
    q = h5py.File(a.episode_dir / "trajectory.h5")["observation/robot_state/joint_positions"][:]
    r = mujoco.Renderer(m, H, W)
    rows, pooled = {}, []
    for i, k in enumerate(ks[1:], start=1):
        d.qpos[qa] = q[k]
        mujoco.mj_forward(m, d)
        r.enable_segmentation_rendering(); r.update_scene(d, camera="ext"); seg = r.render(); r.disable_segmentation_rendering()
        r.enable_depth_rendering(); r.update_scene(d, camera="ext"); zr = r.render().copy(); r.disable_depth_rendering()
        mask = binary_erosion((seg[..., 0] >= 0) & (seg[..., 1] == int(mujoco.mjtObj.mjOBJ_GEOM)), iterations=3)
        zm = D[i]
        ok = mask & (zm > 0)
        ratio = zm[ok] / zr[ok]
        pooled.append(zr[ok] / zm[ok])
        rows[k] = {"robot_px": int(ok.sum()), "mono_over_render_median": round(float(np.median(ratio)), 4),
                   "mono_over_render_iqr": [round(float(np.percentile(ratio, q_)), 4) for q_ in (25, 75)],
                   "abs_err_median_cm": round(100 * float(np.median(np.abs(zm[ok] - zr[ok]))), 2),
                   "render_depth_median_m": round(float(np.median(zr[ok])), 4)}
    s_robot = float(np.median(np.concatenate(pooled)))
    sf = np.load(a.scene_dir / "s2_da/da/exports/npz/results.npz")["depth"][0]
    from PIL import Image
    d0 = np.asarray(Image.fromarray(D[0]).resize((sf.shape[1], sf.shape[0]), Image.BILINEAR))
    okl = (sf > 0) & (d0 > 0)
    k_link = float(np.median(d0[okl] / sf[okl]))
    res = {"uuid": uuid, "steps": ks, "da3_res": [H, W], "robot": rows, "s_robot": round(s_robot, 4),
           "k_link_joint_f0_over_scene_f0": round(k_link, 4), "scene_scale": round(s_robot * k_link, 4),
           "scene_dir": str(a.scene_dir)}
    (a.out / "mono_check.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

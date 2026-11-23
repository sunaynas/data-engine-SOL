"""D0: check the KarlP DROID calibration before any replay.

Renders robosuite's Panda + Robotiq85Gripper at the recorded joint angles of chosen steps, from a camera placed with
KarlP cam2base (camera -> robot base, [x y z rx ry rz], Euler xyz, OpenCV camera axes assumed) and KarlP intrinsics
(cameraMatrix = [fx, cx, fy, cy]), and overlays the robot silhouette on the real DROID frame of the same step.
If the silhouette sits on the real arm, the extrinsics convention is right. MuJoCo/robosuite only.
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
from pathlib import Path

import h5py
import imageio
import mujoco
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation as R

from robosuite.models.grippers import Robotiq85Gripper
from robosuite.models.robots import Panda


def cam2base_matrix(v6):
    T = np.eye(4)
    T[:3, :3] = R.from_euler("xyz", v6[3:]).as_matrix()
    T[:3, 3] = v6[:3]
    return T


def camera_xml(name, c2w, fx, fy, cx, cy, W, H):
    """OpenCV camera pose -> MuJoCo camera (looks down -z, y up), intrinsics via sensorsize/focalpixel."""
    Rm = c2w[:3, :3] @ np.diag([1.0, -1.0, -1.0])
    xy = " ".join(f"{v:.6f}" for v in np.concatenate([Rm[:, 0], Rm[:, 1]]))
    return (f'<camera name="{name}" pos="{" ".join(f"{v:.6f}" for v in c2w[:3, 3])}" xyaxes="{xy}" '
            f'resolution="{W} {H}" sensorsize="{W / 1000} {H / 1000}" focalpixel="{fx} {fy}" '
            f'principalpixel="{cx - W / 2} {H / 2 - cy}"/>')


def robot_spec():
    robot = Panda()
    robot.add_gripper(Robotiq85Gripper())
    return mujoco.MjSpec.from_string(robot.get_xml())


def build(c2b, K, W, H):
    """World = robot base frame. Returns (model, arm qpos addresses, gripper actuator ids)."""
    spec = robot_spec()
    fx, cx, fy, cy = K
    # OpenCV camera axes -> MuJoCo camera axes (MuJoCo looks down -z with +y up). The orientation is set as a quat
    # here: a spec camera built from xyaxes keeps it in .alt, so copying .quat from one would give identity.
    Rm = c2b[:3, :3] @ np.diag([1.0, -1.0, -1.0])
    x, y, z, w = R.from_matrix(Rm).as_quat()
    newc = spec.worldbody.add_camera(name="ext", pos=c2b[:3, 3], quat=[w, x, y, z])
    newc.resolution = [W, H]
    newc.sensor_size = [W / 1000, H / 1000]
    newc.focal_pixel = [fx, fy]
    newc.principal_pixel = [cx - W / 2, H / 2 - cy]
    spec.visual.global_.offwidth = W
    spec.visual.global_.offheight = H
    m = spec.compile()
    return m


def arm_qadr(m):
    names = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j) for j in range(m.njnt)]
    arm = [j for j, n in enumerate(names) if n and n.startswith("robot0_joint")]
    arm.sort(key=lambda j: int(names[j].split("joint")[-1]))
    assert len(arm) == 7, names
    return [m.jnt_qposadr[j] for j in arm], names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", required=True, type=Path)
    ap.add_argument("--karlp", required=True, type=Path)
    ap.add_argument("--steps", default="0,60,100")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    meta = json.loads(next(args.episode_dir.glob("metadata_*.json")).read_text())
    uuid = meta["uuid"]
    ext = json.loads((args.karlp / "cam2base_extrinsics.json").read_text())[uuid]
    serial = next(k for k in ext if k.isdigit())
    intr = json.loads((args.karlp / "intrinsics.json").read_text())[uuid][serial]
    W, H = intr["width"], intr["height"]
    c2b = cam2base_matrix(np.asarray(ext[serial]))
    m = build(c2b, intr["cameraMatrix"], W, H)
    d = mujoco.MjData(m)
    qadr, names = arm_qadr(m)
    q = h5py.File(args.episode_dir / "trajectory.h5")["observation/robot_state/joint_positions"][:]
    reader = imageio.get_reader(args.episode_dir / "recordings/MP4" / f"{serial}.mp4", "ffmpeg")
    n_frames = reader.count_frames()
    r = mujoco.Renderer(m, H, W)
    tiles, stats = [], []
    for k in [int(s) for s in args.steps.split(",")]:
        d.qpos[qadr] = q[k]
        mujoco.mj_forward(m, d)
        r.enable_segmentation_rendering()
        r.update_scene(d, camera="ext")
        seg = r.render()
        r.disable_segmentation_rendering()
        mask = seg[..., 0] >= 0
        img = reader.get_data(min(k, n_frames - 1)).astype(float)
        img[mask] = 0.45 * img[mask] + 0.55 * np.array([255, 0, 255])
        tiles.append(Image.fromarray(img.astype(np.uint8)).resize((640, 360)))
        stats.append({"step": k, "robot_px": int(mask.sum()), "frame_idx": min(k, n_frames - 1)})
    canvas = Image.new("RGB", (640 * len(tiles), 360))
    for i, t in enumerate(tiles):
        canvas.paste(t, (640 * i, 0))
    canvas.save(args.out / f"calib_overlay_{meta['lab']}.png")
    res = {"uuid": uuid, "serial": serial, "karlp_quality": ext.get("quality_metric"), "source": ext.get("source"),
           "n_steps": len(q), "n_video_frames": n_frames, "overlays": stats}
    (args.out / f"calib_{meta['lab']}.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    main()

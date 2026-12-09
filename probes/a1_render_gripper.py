"""A1 (part 2, CPU): render the sim gripper through the KarlP camera at every step, for a sweep of mount rolls.

World = robot base frame (as d0_droid_calib_check.py). Robot: robosuite Panda + Robotiq85Gripper (the 2F-85 model whose
pad positions the Dec 4 parallel jaw copied). The gripper is mounted on robosuite's right_hand; a roll offset theta
about the hand z axis (the flange axis) is applied to the gripper root body (`gripper0_robotiq_85_adapter_link`).
theta = 0 is robosuite's mount, the one every replay so far used.
Finger opening: robosuite's own position actuators driven to ctrl = 0.8 * gripper_position, gravity off, arm held,
state carried over from the previous step (200 substeps per step), so the linkage is the one robosuite simulates.

Per step and theta, saved (downscaled to --scale of the camera resolution):
  - gripper mask (all geoms of gripper0_* bodies), arm mask (robot0_* bodies, at theta 0 only)
  - projected pixels: grip site (TCP), left / right inner-finger pad centres, flange (right_hand origin)
Output: <out>/<lab>_render.npz + <lab>_render.json. Rendering: EGL (use Mesa / CPU when the GPU is shared).
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
import argparse
import json
import sys
from pathlib import Path

import h5py
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation as R

sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import cam2base_matrix  # noqa: E402
from robosuite.models.grippers import Robotiq85Gripper  # noqa: E402
from robosuite.models.robots import Panda  # noqa: E402


def build(c2b, K, W, H, theta_deg):
    robot = Panda()
    robot.add_gripper(Robotiq85Gripper())
    spec = mujoco.MjSpec.from_string(robot.get_xml())
    root = next(b for b in spec.bodies if b.name == "gripper0_robotiq_85_adapter_link")
    x, y, z, w = R.from_euler("z", theta_deg, degrees=True).as_quat()
    root.quat = [w, x, y, z]
    fx, cx, fy, cy = K
    Rm = c2b[:3, :3] @ np.diag([1.0, -1.0, -1.0])
    x, y, z, w = R.from_matrix(Rm).as_quat()
    cam = spec.worldbody.add_camera(name="ext", pos=c2b[:3, 3], quat=[w, x, y, z])
    cam.resolution = [W, H]
    cam.sensor_size = [W / 1000, H / 1000]
    cam.focal_pixel = [fx, fy]
    cam.principal_pixel = [cx - W / 2, H / 2 - cy]
    spec.visual.global_.offwidth, spec.visual.global_.offheight = W, H
    spec.option.gravity = [0, 0, 0]
    return spec.compile()


def project(p_base, c2b, K):
    fx, cx, fy, cy = K
    b2c = np.linalg.inv(c2b)
    pc = b2c[:3, :3] @ p_base + b2c[:3, 3]
    return [fx * pc[0] / pc[2] + cx, fy * pc[1] / pc[2] + cy, pc[2]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", type=Path, required=True)
    ap.add_argument("--karlp", type=Path, required=True)
    ap.add_argument("--thetas", default="-90:90:5", help="start:stop:step degrees (inclusive)")
    ap.add_argument("--scale", type=float, default=0.5, help="render at this fraction of the camera resolution")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    meta = json.loads(next(a.episode_dir.glob("metadata_*.json")).read_text())
    uuid = meta["uuid"]
    ext = json.loads((a.karlp / "cam2base_extrinsics.json").read_text())[uuid]
    serial = next(k for k in ext if k.isdigit())
    intr = json.loads((a.karlp / "intrinsics.json").read_text())[uuid][serial]
    W0, H0 = intr["width"], intr["height"]
    W, H = int(W0 * a.scale), int(H0 * a.scale)
    fx, cx, fy, cy = intr["cameraMatrix"]
    K = [fx * a.scale, cx * a.scale, fy * a.scale, cy * a.scale]
    c2b = cam2base_matrix(np.asarray(ext[serial]))
    f = h5py.File(a.episode_dir / "trajectory.h5")
    q = f["observation/robot_state/joint_positions"][:]
    g = np.clip(f["observation/robot_state/gripper_position"][:], 0, 1)
    T = len(q)
    t0, t1, ts = [float(x) for x in a.thetas.split(":")]
    thetas = np.arange(t0, t1 + 1e-6, ts)
    grip_masks = np.zeros((T, len(thetas), H, W), bool)
    arm_mask = np.zeros((T, H, W), bool)
    pts = np.zeros((T, len(thetas), 4, 3))  # tcp, padL, padR, flange: (u, v, depth)
    for it, th in enumerate(thetas):
        m = build(c2b, K, W, H, th)
        d = mujoco.MjData(m)
        jn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j) or "" for j in range(m.njnt)]
        arm = sorted([j for j, n in enumerate(jn) if n.startswith("robot0_joint")], key=lambda j: int(jn[j][-1]))
        qa, va = [m.jnt_qposadr[j] for j in arm], [m.jnt_dofadr[j] for j in arm]
        bn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "" for b in range(m.nbody)]
        gbody = np.array([n.startswith("gripper0_") for n in bn])
        rbody = np.array([n.startswith("robot0_") for n in bn])
        site = next(i for i in range(m.nsite) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SITE, i) or "") == "gripper0_grip_site")
        padL = bn.index("gripper0_left_inner_finger")
        padR = bn.index("gripper0_right_inner_finger")
        hand = bn.index("robot0_right_hand")
        acts = [i for i in range(m.nu) if "finger_1" in (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or "")
                or "finger_2" in (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or "")]
        assert len(acts) == 2
        geom_body = m.geom_bodyid
        ggeom = gbody[geom_body]
        rgeom = rbody[geom_body]
        # pad centre: the inner-finger pad geom centres (collision boxes), else body origin
        gn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, i) or "" for i in range(m.ngeom)]
        padgL = [i for i, n in enumerate(gn) if "left" in n and "fingerpad" in n and "collision" in n]
        padgR = [i for i, n in enumerate(gn) if "right" in n and "fingerpad" in n and "collision" in n]
        rend = mujoco.Renderer(m, H, W)
        rend.enable_segmentation_rendering()
        for k in range(T):
            d.qpos[qa] = q[k]
            d.qvel[:] = 0
            for _ in range(200):
                d.qpos[qa] = q[k]
                d.qvel[va] = 0
                d.ctrl[acts] = 0.8 * g[k]
                mujoco.mj_step(m, d)
            mujoco.mj_forward(m, d)
            rend.update_scene(d, camera="ext")
            seg = rend.render()
            gid = seg[..., 0]
            isgeom = seg[..., 1] == int(mujoco.mjtObj.mjOBJ_GEOM)
            valid = isgeom & (gid >= 0)
            gm = np.zeros((H, W), bool)
            gm[valid] = ggeom[gid[valid]]
            grip_masks[k, it] = gm
            if th == 0:
                am = np.zeros((H, W), bool)
                am[valid] = rgeom[gid[valid]]
                arm_mask[k] = am
            pL = d.geom_xpos[padgL].mean(0) if padgL else d.xpos[padL]
            pR = d.geom_xpos[padgR].mean(0) if padgR else d.xpos[padR]
            for i, p in enumerate([d.site_xpos[site], pL, pR, d.xpos[hand]]):
                pts[k, it, i] = project(p, c2b, K)
        print(f"theta {th:+.0f} done", flush=True)
    np.savez_compressed(a.out / f"{a.episode_dir.name}_render.npz", grip=np.packbits(grip_masks, axis=-1),
                        arm=np.packbits(arm_mask, axis=-1), pts=pts, thetas=thetas, shape=[T, len(thetas), H, W], g=g)
    (a.out / f"{a.episode_dir.name}_render.json").write_text(json.dumps(
        {"uuid": uuid, "serial": serial, "W": W, "H": H, "scale": a.scale, "K_scaled": K, "thetas": thetas.tolist(),
         "n_steps": T, "pad_geoms_found": [len(padgL), len(padgR)]}, indent=1))


if __name__ == "__main__":
    main()

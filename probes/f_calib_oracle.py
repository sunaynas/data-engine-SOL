"""O1 (recon-fixes.md, Dec 11): ORACLE camera-to-robot calibration, a labelled diagnostic and never a method.
Uses the robot (only) at the demo's grasp and release frames: rendered robot depth vs SAM 3 robot mask + stereo depth inside a
15 cm window (projected) round KarlP's grip site. Cost per union pixel: 1 if only one has it, else min(|dz|/5 cm, 1).
|rot| <= 8 deg, |t| <= 10 cm. Writes runs/fix/calib_oracle/<scene>/calib.json (key c2b_new). CPU."""
import os
os.environ.setdefault("MUJOCO_GL", "egl")
import argparse, json, sys
from pathlib import Path
import cv2, h5py, mujoco, numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation as Rot
sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import build, arm_qadr, cam2base_matrix  # noqa: E402
ap = argparse.ArgumentParser(); ap.add_argument("--scene", required=True); a = ap.parse_args(); sc = a.scene
KP = Path.home() / "vla-recon/droid/karlp"; ep = Path.home() / "vla-recon/droid" / sc[3:]
uuid = json.loads(next(ep.glob("metadata_*.json")).read_text())["uuid"]; st = json.loads(Path(f"runs/a5/{sc}/stereo/stereo.json").read_text())
c2b = cam2base_matrix(np.asarray(json.loads((KP / "cam2base_extrinsics.json").read_text())[uuid][st["serial"]]))
W, H = 640, 360; s = st["scale"]; K = [v * s for v in st["K_full"]]; fx, cx, fy, cy = K
m = build(c2b, K, W, H); d = mujoco.MjData(m); qadr, names = arm_qadr(m); cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, "ext")
rs = mujoco.Renderer(m, H, W); rs.enable_segmentation_rendering(); rd = mujoco.Renderer(m, H, W); rd.enable_depth_rendering()
f = h5py.File(ep / "trajectory.h5"); q = f["observation/robot_state/joint_positions"][:]
z = np.load(f"runs/fix-eye/{sc}/replay/c11_stereo_refit-none/traj.npz"); g = z["g"]
kg = json.loads(Path(f"runs/fix-eye/{sc}/replay/c11_stereo_refit-none/replay.json").read_text())["grasp_step"]
kr = next((i for i in range(kg + 1, len(g)) if g[i] < 0.5), len(g) - 1)
obs = []
for k, D in ((kg, Path(f"runs/a5/{sc}/stereo")), (kr, Path(f"runs/fix/release_stereo/{sc}"))):
    dep = np.load(D / f"depth_{k:03d}.npy"); rm = cv2.resize(cv2.imread(f"runs/fix/robot_masks/{sc}/robot_{k}.png", 0), (W, H), interpolation=cv2.INTER_NEAREST) > 127
    p = (np.linalg.inv(c2b) @ np.r_[z["grip_site"][k], 1])[:3]; u, v, r = p[0] / p[2] * fx + cx, p[1] / p[2] * fy + cy, 0.15 * fx / p[2]
    win = np.zeros((H, W), bool); win[max(0, int(v - r)):int(v + r), max(0, int(u - r)):int(u + r)] = True
    obs.append((k, dep, rm & win, win))

def c2b_of(x):
    T = np.eye(4); T[:3, :3] = Rot.from_rotvec(x[:3]).as_matrix()
    piv = (np.linalg.inv(c2b) @ np.r_[z["grip_site"][kg], 1])[:3]; T[:3, 3] = piv - T[:3, :3] @ piv + x[3:]  # rotate about the gripper
    return c2b @ np.linalg.inv(T)

def cost(x):
    if np.linalg.norm(x[:3]) > np.radians(8) or np.linalg.norm(x[3:]) > 0.10: return 2.0
    cb = c2b_of(x); xq, yq, zq, wq = Rot.from_matrix(cb[:3, :3] @ np.diag([1., -1., -1.])).as_quat(); m.cam_pos[cid] = cb[:3, 3]; m.cam_quat[cid] = [wq, xq, yq, zq]; out = []
    for k, dep, rm, win in obs:
        d.qpos[qadr] = q[k]; mujoco.mj_forward(m, d)
        rs.update_scene(d, camera="ext"); sil = (rs.render()[..., 0] >= 0) & win; rd.update_scene(d, camera="ext"); z_r = rd.render()
        both = sil & rm; un = sil | rm; e = np.ones(un.sum()); b = both[un]; e[b] = np.minimum(np.abs(z_r[un][b] - dep[un][b]) / 0.05, 1); out.append(float(np.nan_to_num(e, nan=1).mean()))
    return float(np.mean(out))

x0 = np.zeros(6); c0 = cost(x0); best = None
for sr, stp in ((1, .01), (3, .03)):
    sim = np.vstack([x0] + [x0 + np.eye(6)[i] * ([np.radians(sr)] * 3 + [stp] * 3)[i] for i in range(6)])
    res = minimize(cost, x0, method="Nelder-Mead", options={"initial_simplex": sim, "maxfev": 700, "xatol": 1e-4, "fatol": 1e-4})
    if best is None or res.fun < best.fun: best = res
x = best.x if best.fun < c0 else x0; cb = c2b_of(x)
out = {"scene": sc, "ORACLE": "uses demo grasp/release frames; diagnostic only", "frames": [int(kg), int(kr)], "robot_px": [int(o[2].sum()) for o in obs], "cost_before": round(c0, 3),
       "cost_after": round(float(best.fun), 3), "rot_deg": round(float(np.degrees(np.linalg.norm(x[:3]))), 2), "shift_at_gripper_cm": np.round(100 * x[3:], 2).tolist(), "c2b_new": cb.tolist()}
O = Path(f"runs/fix/calib_oracle/{sc}"); O.mkdir(parents=True, exist_ok=True); (O / "calib.json").write_text(json.dumps(out, indent=1))
print({k: v for k, v in out.items() if k != "c2b_new"})

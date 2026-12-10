"""Direct calibration check on the robot, frame 0 only (recon-fixes.md rule, Dec 10). Diagnostic: no scene rebuilt.
Renders the Panda arm links (robosuite Panda + Robotiq85, gripper excluded from the mask) at step-0 joints from the
KarlP camera at the stereo resolution, fits a trimmed rigid ICP rendered arm -> stereo frame-0 points, and maps the
10 object centres (runs/fix/container_offset.json) through the corrected calibration. CPU (Mesa EGL)."""
import os
os.environ.setdefault("MUJOCO_GL", "egl")
import json, sys
from pathlib import Path
import h5py, mujoco, numpy as np
from scipy.ndimage import binary_dilation
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as Rot
sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import build, arm_qadr, cam2base_matrix  # noqa: E402

KP = Path.home() / "vla-recon/droid/karlp"
EXT = json.loads((KP / "cam2base_extrinsics.json").read_text()); INTR = json.loads((KP / "intrinsics.json").read_text())

def kabsch(A, B):
    ca, cb = A.mean(0), B.mean(0); U, _, Vt = np.linalg.svd((A - ca).T @ (B - cb))
    D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]); Rr = Vt.T @ D @ U.T
    return Rr, cb - Rr @ ca

def icp(A, B, iters=30, trim=0.8):
    tree = cKDTree(B); Rr, t = np.eye(3), np.zeros(3)
    for _ in range(iters):
        X = A @ Rr.T + t; d, j = tree.query(X); keep = d <= np.quantile(d, trim)
        R2, t2 = kabsch(X[keep], B[j[keep]]); Rr, t = R2 @ Rr, R2 @ t + t2
    d, _ = tree.query(A @ Rr.T + t); return Rr, t, float(np.sqrt(np.mean(np.sort(d)[: int(trim * len(d))] ** 2)))

rows = json.loads(Path("runs/fix/container_offset.json").read_text())
res = {}
for sc in sorted({r["scene"] for r in rows}):
    ep = Path.home() / "vla-recon/droid" / sc[3:]; uuid = json.loads(next(ep.glob("metadata_*.json")).read_text())["uuid"]
    st = json.loads(Path(f"runs/a5/{sc}/stereo/stereo.json").read_text()); s = st["scale"]; serial = st["serial"]
    c2b = cam2base_matrix(np.asarray(EXT[uuid][serial]))
    spec = json.loads(Path(f"runs/fix-eye/{sc}/stereo-refit/scene_spec.json").read_text())
    assert np.allclose(c2b, np.asarray(spec["cam2world"]), atol=1e-6), "scene world != KarlP base frame"
    depth = np.load(f"runs/a5/{sc}/stereo/depth_000.npy"); Hd, Wd = depth.shape
    fx, cx, fy, cy = [v * s for v in st["K_full"]]
    m = build(c2b, [fx, cx, fy, cy], Wd, Hd); d = mujoco.MjData(m); qadr, _ = arm_qadr(m)
    d.qpos[qadr] = h5py.File(ep / "trajectory.h5")["observation/robot_state/joint_positions"][0]; mujoco.mj_forward(m, d)
    r = mujoco.Renderer(m, Hd, Wd)
    r.enable_segmentation_rendering(); r.update_scene(d, camera="ext"); seg = r.render(); r.disable_segmentation_rendering()
    r.enable_depth_rendering(); r.update_scene(d, camera="ext"); zr = r.render(); r.disable_depth_rendering()
    gid = seg[..., 0]; isgeom = seg[..., 1] == int(mujoco.mjtObj.mjOBJ_GEOM)
    body = np.where(isgeom & (gid >= 0), m.geom_bodyid[np.clip(gid, 0, m.ngeom - 1)], -1)
    arm_b = [b for b in range(m.nbody) if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or "").startswith("robot0_link")]
    arm = np.isin(body, arm_b)
    def pts(z, msk):
        v, u = np.nonzero(msk & np.isfinite(z) & (z > 0.1) & (z < 5)); zz = z[v, u]
        return np.stack([(u - cx) / fx * zz, (v - cy) / fy * zz, zz], 1)
    A = pts(zr, arm); B = pts(depth, binary_dilation(arm, iterations=20))
    tree = cKDTree(B); d0, _ = tree.query(A); rms0 = float(np.sqrt(np.mean(np.sort(d0)[: int(0.8 * len(d0))] ** 2)))
    Rc, tc, rms1 = icp(A, B)
    Tc = np.eye(4); Tc[:3, :3], Tc[:3, 3] = Rc, tc; c2b_new = c2b @ np.linalg.inv(Tc)
    Rb = c2b[:3, :3] @ Rc.T @ c2b[:3, :3].T
    res[sc] = {"n_arm_pts": int(len(A)), "n_stereo_pts": int(len(B)), "arm_rms_before_cm": round(100 * rms0, 2),
               "arm_rms_after_cm": round(100 * rms1, 2), "yaw_about_base_z_deg": round(float(np.degrees(np.arctan2(Rb[1, 0], Rb[0, 0]))), 2),
               "total_rotation_deg": round(float(np.degrees(Rot.from_matrix(Rc).magnitude())), 2), "translation_cam_cm": np.round(100 * tc, 2).tolist(),
               "reliable": bool(len(A) >= 500 and rms1 <= 0.02), "c2b_new": c2b_new.tolist()}
    print(sc, {k: v for k, v in res[sc].items() if k != "c2b_new"})

# test: remap object centres through the corrected calibration, sideways error vs the same grip sites
E0, E1, SW0, SW1, shift = [], [], [], [], []
for r in rows:
    sc = r["scene"]; R_ = Path(f"runs/fix-eye/{sc}")
    spec = json.loads((R_ / "stereo-refit/scene_spec.json").read_text()); rep = json.loads((R_ / "replay/c11_stereo_refit-none/replay.json").read_text())
    z = np.load(R_ / "replay/c11_stereo_refit-none/traj.npz"); o = spec["objects"][int(rep[r["role"]][1:])]
    q = o["init_quat_wxyz"]; Rm = Rot.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    com = np.asarray(o["init_pos"]) + Rm @ np.asarray(o["inertial_pos"]); site = z["grip_site"][r["ref_step"]]
    c2b = np.asarray(spec["cam2world"]); c2b_new = np.asarray(res[sc]["c2b_new"])
    com_new = c2b_new[:3, :3] @ (np.linalg.inv(c2b) @ np.append(com, 1))[:3] + c2b_new[:3, 3]
    cam = c2b[:3, 3]; ray = (com - cam)[:2]; ray /= np.linalg.norm(ray); side = np.array([-ray[1], ray[0]])
    for c, E, SW in ((com, E0, SW0), (com_new, E1, SW1)):
        e = (c - site)[:2]; E.append(e); SW.append(float(e @ side))
    shift.append(100 * float(np.linalg.norm((com_new - com)[:2])))
    print(f"{sc[3:25]:22s} {r['role']:9s} sideways {100*SW0[-1]:5.1f} -> {100*SW1[-1]:5.1f} cm  horiz {100*np.linalg.norm(E0[-1]):4.1f} -> {100*np.linalg.norm(E1[-1]):4.1f}  (centre moved {shift[-1]:.1f} cm)")
rms = lambda E: round(100 * float(np.sqrt((np.asarray(E) ** 2).sum(1).mean())), 2)
summ = {"mean_sideways_cm_before": round(100 * np.mean(SW0), 2), "mean_sideways_cm_after": round(100 * np.mean(SW1), 2),
        "horiz_rms_cm_before": rms(E0), "horiz_rms_cm_after": rms(E1), "median_centre_shift_cm": round(float(np.median(shift)), 2)}
print(summ)
Path("runs/fix/calib_arm.json").write_text(json.dumps({"scenes": res, "test": summ}, indent=1))

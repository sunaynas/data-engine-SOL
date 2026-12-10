"""F9 (recon-fixes.md, Dec 10): refine KarlP cam2base from the robot silhouette at frame 0 only.
Renders robosuite Panda + Robotiq85 (all robot geoms) at the recorded joints, half resolution, and maximises the IoU with
the SAM 3 real-robot mask (f_robot_masks.py) over a small rigid correction T (camera frame; c2b_new = c2b @ inv(T)),
|rot| <= 5 deg, |t| <= 10 cm, Nelder-Mead from zero; kept only if the frame-0 IoU rises. Diagnostic: IoU at the grasp
step before / after (grading only). CPU (Mesa EGL). Writes runs/fix/calib_sil/<scene>/calib.json + overlay.jpg."""
import os
os.environ.setdefault("MUJOCO_GL", "egl")
import argparse, json, sys
from pathlib import Path
import h5py, mujoco, numpy as np
from PIL import Image
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation as Rot
sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import build, arm_qadr, cam2base_matrix  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--scene", required=True); ap.add_argument("--grasp-step", type=int, required=True)
a = ap.parse_args()
KP = Path.home() / "vla-recon/droid/karlp"; ep = Path.home() / "vla-recon/droid" / a.scene[3:]
uuid = json.loads(next(ep.glob("metadata_*.json")).read_text())["uuid"]
st = json.loads(Path(f"runs/a5/{a.scene}/stereo/stereo.json").read_text()); ser = st["serial"]
c2b = cam2base_matrix(np.asarray(json.loads((KP / "cam2base_extrinsics.json").read_text())[uuid][ser]))
fx, cx, fy, cy = json.loads((KP / "intrinsics.json").read_text())[uuid][ser]["cameraMatrix"]
S = 0.5; W, H = 640, 360
m = build(c2b, [fx * S, cx * S, fy * S, cy * S], W, H); d = mujoco.MjData(m); qadr, _ = arm_qadr(m)
cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, "ext"); r = mujoco.Renderer(m, H, W); r.enable_segmentation_rendering()
q = h5py.File(ep / "trajectory.h5")["observation/robot_state/joint_positions"][:]
MD = Path(f"runs/fix/robot_masks/{a.scene}")
real = {k: np.asarray(Image.open(MD / f"robot_{k}.png").resize((W, H), Image.NEAREST)) > 127 for k in (0, a.grasp_step)}

def c2b_of(x):
    T = np.eye(4); T[:3, :3] = Rot.from_rotvec(x[:3]).as_matrix(); T[:3, 3] = x[3:]; return c2b @ np.linalg.inv(T)

def render(cb, k):
    Rm = cb[:3, :3] @ np.diag([1.0, -1.0, -1.0]); xq, yq, zq, wq = Rot.from_matrix(Rm).as_quat()
    m.cam_pos[cid] = cb[:3, 3]; m.cam_quat[cid] = [wq, xq, yq, zq]
    d.qpos[qadr] = q[k]; mujoco.mj_forward(m, d); r.update_scene(d, camera="ext"); return r.render()[..., 0] >= 0

def iou(A, B): return float((A & B).sum() / max(1, (A | B).sum()))
def cost(x):
    if np.linalg.norm(x[:3]) > np.radians(5) or np.linalg.norm(x[3:]) > 0.10: return 1.0
    return 1 - iou(render(c2b_of(x), 0), real[0])

x0 = np.zeros(6); i0 = 1 - cost(x0)
best = None
for step in ([np.radians(1)] * 3 + [0.01] * 3, [np.radians(2.5)] * 3 + [0.03] * 3):  # two simplex sizes, keep the better
    sim = np.vstack([x0] + [x0 + np.eye(6)[i] * step[i] for i in range(6)])
    res = minimize(cost, x0, method="Nelder-Mead", options={"initial_simplex": sim, "maxfev": 600, "xatol": 1e-4, "fatol": 1e-4})
    if best is None or res.fun < best.fun: best = res
x = best.x if 1 - best.fun > i0 else x0
cbn = c2b_of(x)
out = {"scene": a.scene, "iou_frame0_before": round(i0, 4), "iou_frame0_after": round(1 - cost(x), 4), "kept": bool((x != 0).any()),
       "rot_deg": round(float(np.degrees(np.linalg.norm(x[:3]))), 2), "t_cm": round(100 * float(np.linalg.norm(x[3:])), 2),
       "x": np.round(x, 5).tolist(),
       "iou_grasp_before": round(iou(render(c2b, a.grasp_step), real[a.grasp_step]), 4),
       "iou_grasp_after": round(iou(render(cbn, a.grasp_step), real[a.grasp_step]), 4), "c2b_new": cbn.tolist()}
O = Path(f"runs/fix/calib_sil/{a.scene}"); O.mkdir(parents=True, exist_ok=True); (O / "calib.json").write_text(json.dumps(out, indent=1))
tiles = []
for k in (0, a.grasp_step):
    img = np.asarray(Image.open(MD / f"frame_{k}.png").resize((W, H))).astype(float)
    for cb, col in ((c2b, [255, 0, 255]), (cbn, [0, 255, 0])):
        e = render(cb, k); edge = e ^ np.roll(e, 1, 0) | e ^ np.roll(e, 1, 1); img[edge] = col
    rm = real[k]; img[rm & ~(np.roll(rm, 2, 1))] = [255, 255, 0]
    tiles.append(Image.fromarray(img.astype(np.uint8)))
cv = Image.new("RGB", (2 * W, H)); cv.paste(tiles[0], (0, 0)); cv.paste(tiles[1], (W, 0)); cv.save(O / "overlay.jpg", quality=85)
print({k: v for k, v in out.items() if k != "c2b_new"})

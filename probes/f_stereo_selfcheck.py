"""Stereo self-consistency check (recon-fixes.md, rule fixed Dec 11 before code). CPU, read-only.

S1: KarlP cam2base vs DROID's own <serial>_left/_right extrinsics (step 0).
S2: calibration-free grasp check in the left camera frame: object centroid (frame-0 stereo, eroded mask) vs the real
    gripper's fingertips (SAM 3 robot mask at the grasp step + grasp-step stereo depth, points within 3 cm of the lowest
    robot point above the frame-0 table plane). Same split with the FK grip site (KarlP) for comparison.
S3: existing d2b depth ratios.
"""
import argparse, json, sys
from pathlib import Path
import cv2, h5py, numpy as np
from scipy.ndimage import binary_erosion
sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import cam2base_matrix  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--scenes", nargs="+", required=True)
ap.add_argument("--role", default="object", choices=["object", "container"]); ap.add_argument("--at", default="grasp", choices=["grasp", "release"])
ap.add_argument("--depth-root", type=Path, default=None, help="dir holding <scene>/depth_<k>.npy (default: runs/a5/<scene>/stereo)")
ap.add_argument("--cond", default="c11_stereo_refit"); ap.add_argument("--out", type=Path, required=True); a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
KP = json.loads((Path.home() / "vla-recon/droid/karlp/cam2base_extrinsics.json").read_text())
rng = np.random.default_rng(0)


def down(m, Hd, Wd, s):
    return m[np.ix_((np.arange(Hd) / s).astype(int).clip(0, m.shape[0] - 1), (np.arange(Wd) / s).astype(int).clip(0, m.shape[1] - 1))]


def ransac_plane(P, it=500, thr=0.01):
    best = None
    for _ in range(it):
        p = P[rng.choice(len(P), 3, replace=False)]; n = np.cross(p[1] - p[0], p[2] - p[0])
        if np.linalg.norm(n) < 1e-9: continue
        n /= np.linalg.norm(n); d = -n @ p[0]; inl = np.abs(P @ n + d) < thr
        if best is None or inl.sum() > best[2].sum(): best = (n, d, inl)
    n, d, inl = best; Q = P[inl]; c = Q.mean(0); n = np.linalg.svd(Q - c, full_matrices=False)[2][-1]; d = -n @ c
    if d < 0: n, d = -n, -d  # camera (origin) on the positive side: height = n.P + d > 0 above the table
    return n, d


rows = []
for sc in a.scenes:
    ep = Path.home() / "vla-recon/droid" / sc.removeprefix("a5_")
    meta = json.loads(next(ep.glob("metadata_*.json")).read_text()); kp = KP[meta["uuid"]]
    serial = next(k for k in kp if k.isdigit()); c2b = cam2base_matrix(np.asarray(kp[serial]))
    ext = h5py.File(ep / "trajectory.h5")["observation/camera_extrinsics"]
    s1 = {lr: round(100 * float(np.linalg.norm(np.asarray(kp[serial][:3]) - ext[f"{serial}_{lr}"][0][:3])), 2) for lr in ("left", "right")}

    A = Path(f"runs/a5/{sc}/stereo"); st = json.loads((A / "stereo.json").read_text()); s = st["scale"]
    fx, cx, fy, cy = [v * s for v in st["K_full"]]
    R = Path(f"runs/fix-eye/{sc}"); rep = json.loads((R / "replay" / f"{a.cond}-none" / "replay.json").read_text())
    z = np.load(R / "replay" / f"{a.cond}-none" / "traj.npz"); k = rep["grasp_step"]
    if a.at == "release":  # release check (rule fd6cfa9): first step after the grasp with commanded gripper < 0.5
        g = z["g"]; k = next((i for i in range(k + 1, len(g)) if g[i] < 0.5), len(g) - 1)
    D = a.depth_root / sc if a.depth_root else A

    def backproject(depth, mask):
        vv, uu = np.nonzero(mask); dz = depth[vv, uu]; g = np.isfinite(dz) & (dz > 0)
        vv, uu, dz = vv[g], uu[g], dz[g]
        return np.stack([(uu - cx) / fx * dz, (vv - cy) / fy * dz, dz], 1), vv, uu

    d0 = np.load(A / "depth_000.npy"); Hd, Wd = d0.shape; M = np.load(A / "masks.npz")
    Pt, _, _ = backproject(d0, binary_erosion(down(M["table"], Hd, Wd, s), iterations=2)); n, dpl = ransac_plane(Pt)
    Po, _, _ = backproject(d0, binary_erosion(down(M[a.role], Hd, Wd, s), iterations=2)); obj = Po.mean(0)

    dk_path = D / f"depth_{k:03d}.npy"; rm_path = Path(f"runs/fix/robot_masks/{sc}/robot_{k}.png")
    row = {"scene": sc, "role": a.role, "at": a.at, "step": int(k), "S1_karlp_to_droid_left_cm": s1["left"], "S1_karlp_to_droid_right_cm": s1["right"],
           "S3_d2b": json.loads((A / "stereo_check.json").read_text())["frames"]}
    if not (dk_path.exists() and rm_path.exists()):
        row["S2"] = f"missing {dk_path.name if not dk_path.exists() else rm_path}"; rows.append(row); print(row); continue
    dk = np.load(dk_path); rm = cv2.imread(str(rm_path), 0) > 127
    Pr, vv, uu = backproject(dk, binary_erosion(down(rm, Hd, Wd, s), iterations=2))
    near = np.linalg.norm(Pr - obj, axis=1) < 0.25; Pr, vv, uu = Pr[near], vv[near], uu[near]  # amendment 2
    if near.sum() < 50:
        row["S2"] = f"invalid: {int(near.sum())} robot pts within 25 cm of the {a.role}"; rows.append(row); print(json.dumps(row)); continue
    h = Pr @ n + dpl; low = np.percentile(h, 2); sel = (h >= low - 0.005) & (h <= low + 0.03)
    # amendment: the base also sits low; keep the image-connected low cluster nearest the object
    lab_img = np.zeros((Hd, Wd), bool); lab_img[vv[sel], uu[sel]] = True
    from scipy.ndimage import label as cc_label
    lab, nlab = cc_label(lab_img, structure=np.ones((3, 3)))
    cl = lab[vv, uu]; best = None
    for j in range(1, nlab + 1):
        mj = sel & (cl == j)
        if mj.sum() < 50: continue
        dj = np.linalg.norm(Pr[mj].mean(0) - obj)
        if best is None or dj < best[0]: best = (dj, mj)
    if best is None:
        row["S2"] = f"invalid: no low robot cluster >= 50 pts near the object ({int(near.sum())} robot pts within 25 cm)"
        rows.append(row); print(json.dumps(row)); continue
    sel = best[1]; tips = Pr[sel].mean(0)
    grip_c = np.linalg.inv(c2b) @ np.r_[z["grip_site"][k], 1.0]; grip_c = grip_c[:3]

    def split(p, ref):
        dvec = p - ref; dvec -= (dvec @ n) * n
        ray = p - (p @ n) * n; ray /= np.linalg.norm(ray)  # camera(origin) -> object, in the plane
        side_dir = np.cross(n, ray)  # same convention as before: up x ray
        return round(100 * float(dvec @ ray), 1), round(100 * float(dvec @ side_dir), 1)

    row.update({"n_robot_pts": int(len(Pr)), "n_tip_pts": int(sel.sum()), "tip_height_above_table_cm": round(100 * float(low), 1),
                "obj_minus_tips_along_side_cm": split(obj, tips), "obj_minus_fk_along_side_cm": split(obj, grip_c),
                "tips_minus_fk_along_side_cm": split(tips, grip_c)})
    # overlay: robot mask (blue), fingertip pixels (red), object centroid (green), FK grip site (yellow)
    img = cv2.imread(str(D / f"left_{k:03d}.png")) if (D / f"left_{k:03d}.png").exists() else cv2.imread(str(A / "left_000.png"))
    img = cv2.resize(img, (Wd, Hd)); img[vv, uu] = (0.5 * img[vv, uu] + [127, 0, 0]).astype(np.uint8); img[vv[sel], uu[sel]] = (0, 0, 255)
    for p, col in ((obj, (0, 255, 0)), (grip_c, (0, 255, 255)), (tips, (255, 0, 255))):
        cv2.circle(img, (int(p[0] / p[2] * fx + cx), int(p[1] / p[2] * fy + cy)), 5, col, 2)
    cv2.imwrite(str(a.out / f"{sc}.jpg"), cv2.resize(img, (2 * Wd, 2 * Hd)))
    rows.append(row); print(json.dumps(row))
(a.out / f"selfcheck_{a.role}_{a.at}.json").write_text(json.dumps(rows, indent=1))

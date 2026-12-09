"""Container offset along the camera ray (recon-fixes.md, rule fixed Dec 9 before measuring). CPU, read-only.

Part 1: sim object / container centre (c11 spec) vs the grip site at the grasp / release step (demo as yardstick),
horizontal, split along the camera ray projected on the table / sideways.
Part 2 (hypothesis H): share of each object's stereo points > 1 cm behind the fitted mesh's camera-facing surface
(z-buffer of 200k mesh surface samples on the depth grid, per pixel), share outside the mesh silhouette, and the
translation-only ICP shift (toward the camera = negative) if the points behind are dropped.
"""
import argparse, json, sys
from pathlib import Path
import numpy as np, trimesh
from scipy.ndimage import binary_erosion
from scipy.spatial.transform import Rotation as Rot
sys.path.insert(0, str(Path(__file__).parent))
from d2c_stereo_spec import icp_scale_translation  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--scenes", nargs="+", required=True)
ap.add_argument("--cond", default="c11_stereo_refit"); ap.add_argument("--specdir", default="stereo-refit")
ap.add_argument("--out", type=Path, required=True); a = ap.parse_args()
rows = []
for sc in a.scenes:
    R = Path(f"runs/fix-eye/{sc}"); A = Path(f"runs/a5/{sc}/stereo")
    spec = json.loads((R / a.specdir / "scene_spec.json").read_text()); fit = json.loads((R / a.specdir / "stereo_fit.json").read_text())
    rep = json.loads((R / "replay" / f"{a.cond}-none" / "replay.json").read_text()); z = np.load(R / "replay" / f"{a.cond}-none" / "traj.npz")
    c2b = np.asarray(spec["cam2world"]); b2c = np.linalg.inv(c2b)
    k = rep["grasp_step"]; g = z["g"]; rel = next((i for i in range(k + 1, len(g)) if g[i] < 0.5), len(g) - 1)
    cam_b = c2b[:3, 3]
    st = json.loads((A / "stereo.json").read_text()); s = st["scale"]; fx, cx, fy, cy = [v * s for v in st["K_full"]]
    depth = np.load(A / "depth_000.npy"); Hd, Wd = depth.shape; M = np.load(A / "masks.npz")
    for body, key in ((rep["object"], "object"), (rep["container"], "container")):
        o = spec["objects"][int(body[1:])]; q = o["init_quat_wxyz"]; Rm = Rot.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
        mesh = trimesh.load(o["visual"], force="mesh"); mesh.apply_scale(o["visual_scale"])
        com = np.asarray(o["init_pos"]) + Rm @ np.asarray(o["inertial_pos"])
        ref = z["grip_site"][k if key == "object" else rel]
        dxy = (com - ref)[:2]; ray = (com - cam_b)[:2]; ray /= np.linalg.norm(ray)
        along, side = float(dxy @ ray), float(dxy @ np.array([-ray[1], ray[0]]))
        # part 2: z-buffer of the mesh in the depth grid
        pts, fi = trimesh.sample.sample_surface(mesh, 200000, seed=0)
        Pb = pts @ Rm.T + np.asarray(o["init_pos"]); Pc = Pb @ b2c[:3, :3].T + b2c[:3, 3]
        u = np.round(Pc[:, 0] / Pc[:, 2] * fx + cx).astype(int); v = np.round(Pc[:, 1] / Pc[:, 2] * fy + cy).astype(int)
        ok = (u >= 0) & (u < Wd) & (v >= 0) & (v < Hd); zb = np.full((Hd, Wd), np.inf)
        np.minimum.at(zb, (v[ok], u[ok]), Pc[ok, 2])
        m = M[key]; m = m[np.ix_((np.arange(Hd) / s).astype(int).clip(0, m.shape[0] - 1), (np.arange(Wd) / s).astype(int).clip(0, m.shape[1] - 1))]
        vv, uu = np.nonzero(binary_erosion(m, iterations=2)); dz = depth[vv, uu]; good = np.isfinite(dz) & (dz > 0)
        vv, uu, dz = vv[good], uu[good], dz[good]
        P = np.stack([(uu - cx) / fx * dz, (vv - cy) / fy * dz, dz], 1)
        inside = np.isfinite(zb[vv, uu]); behind = inside & (dz > zb[vv, uu] + 0.01)
        nrm = mesh.face_normals[fi] @ Rm.T @ b2c[:3, :3].T; facing = np.einsum("ij,ij->i", nrm, Pc) < 0
        shift = None
        if (~behind).sum() > 20:
            _, t, _ = icp_scale_translation(P[~behind], Pc[facing], fix_scale=True)
            shift = float(t @ (P.mean(0) / np.linalg.norm(P.mean(0))))
        rows.append({"scene": sc, "role": key, "label": o["label"], "ref_step": int(k if key == "object" else rel),
                     "horiz_err_cm": round(100 * float(np.linalg.norm(dxy)), 1), "along_ray_cm": round(100 * along, 1), "sideways_cm": round(100 * side, 1),
                     "n_pts": int(len(P)), "share_behind_front_surface": round(float(behind.mean()), 3),
                     "share_outside_silhouette": round(float((~inside).mean()), 3),
                     "icp_shift_without_behind_cm": None if shift is None else round(100 * shift, 1)})
        print(rows[-1])
a.out.write_text(json.dumps(rows, indent=1))

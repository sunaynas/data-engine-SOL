"""M1/M2 (recon-fixes.md, Dec 11): projected width of each c11 object vs its SAM 3 mask at frame 0, and whether each
object's footprint lies on the table box. Read-only, CPU."""
import json, sys
from pathlib import Path
import numpy as np, trimesh
from scipy.spatial.transform import Rotation as Rot
rows = []
for R in sorted(Path("runs/fix-eye").glob("a5_*")):
    sub = sys.argv[1] if len(sys.argv) > 1 else "stereo-refit"
    if not (R / sub / "scene_spec.json").exists(): continue
    sp = json.loads((R / sub / "scene_spec.json").read_text()); fit = json.loads((R / sub / "stereo_fit.json").read_text())
    st = json.loads((Path("runs/a5") / R.name / "stereo/stereo.json").read_text()); fx, cx, fy, cy = st["K_full"]
    M = np.load(Path("runs/a5") / R.name / "stereo/masks.npz"); w2c = np.linalg.inv(np.asarray(sp["cam2world"]))
    x = sp["supports"][0]["xml"]; g = lambda k: np.array([float(v) for v in x.split(f'{k}="')[1].split('"')[0].split()])
    bp, bs, bq = g("pos"), g("size"), g("quat"); Rb = Rot.from_quat(np.roll(bq, -1)).as_matrix()
    for i, o in enumerate(sp["objects"]):
        f = fit["objects"][f"o{i}"]; q = o["init_quat_wxyz"]
        v = (trimesh.load(o["visual"], force="mesh").vertices * np.asarray(o["visual_scale"])) @ Rot.from_quat(np.roll(q, -1)).as_matrix().T + o["init_pos"]
        c = v @ w2c[:3, :3].T + w2c[:3, 3]; u = fx * c[:, 0] / c[:, 2] + cx; vv = fy * c[:, 1] / c[:, 2] + cy
        # filled silhouette via projected triangles
        import cv2
        m = M[f["mask"]]; H, W = m.shape; sil = np.zeros((H, W), np.uint8)
        F = trimesh.load(o["visual"], force="mesh").faces; P = np.stack([u, vv], 1)
        for t in F: cv2.fillConvexPoly(sil, np.round(P[t]).astype(np.int32), 1)
        wd = lambda a, ax: float(np.ptp(np.percentile(np.nonzero(a)[ax], [5, 95])))
        loc = (v - bp) @ Rb; off = np.abs(loc[:, :2]).max(0) - bs[:2]
        ctr = lambda a: np.array([np.nonzero(a)[1].mean(), np.nonzero(a)[0].mean()])
        rows.append({"scene": R.name, "body": f"o{i}", "label": o["label"], "role": f["mask"], "width_ratio": round(wd(m, 1) / wd(sil, 1), 3),
                     "height_ratio": round(wd(m, 0) / wd(sil, 0), 3), "iou": round(float((m & (sil > 0)).sum() / (m | (sil > 0)).sum()), 3),
                     "mask_minus_mesh_px": np.round(ctr(m) - ctr(sil), 1).tolist(), "size_m": f["size_sorted_m"],
                     "outside_table_box_cm": round(100 * float(max(0, off.max())), 1), "table_size_m": fit["table"]["size_m"]})
        print(rows[-1])
Path("runs/fix").joinpath(f"m1_width_{sub}.json").write_text(json.dumps(rows, indent=1))

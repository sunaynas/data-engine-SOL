"""B1: per-object difference of each variant's reconstruction from the base run (rules in report §B1, fixed before
results). Objects are matched by stage-5 iteration (the stage-5 output is shared, so the same object list).
Per object, from each g_pipeline run's 1_build/scene_spec.json (SimFoundry stage 8 pose x stage 11 visual mesh,
before any of our fitting):
  chamfer_mm      symmetric mean nearest-surface distance between the two world-space visual meshes
                  (5,000 surface samples each, fixed seed) - shape and pose together
  box_change_pct  largest relative change of the sorted oriented-box extents
  pos_change_cm, rot_change_deg   change of the stage-8 pose (body origin, rotation angle)
Scene level, from 6_settle/search/settle.json and g_select.py: reference IoU at start / after settle, objects moved
> 2 cm, own-mask score (IoU with SimFoundry's own stage-5 masks, no reference used).
Usage: b1_compare.py --base <pipeline dir> --variants name=<pipeline dir> ... --out <json>
"""
import argparse, json
from pathlib import Path
import numpy as np, trimesh
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R

def world_mesh(o):
    m = trimesh.load(o["visual"], force="mesh", process=False)
    T = np.eye(4); T[:3, :3] = R.from_quat(np.roll(o["init_quat_wxyz"], -1)).as_matrix(); T[:3, 3] = o["init_pos"]
    m.apply_transform(T); return m, T

def chamfer_mm(a, b, n=5000):
    pa = trimesh.sample.sample_surface(a, n, seed=0)[0]; pb = trimesh.sample.sample_surface(b, n, seed=1)[0]
    return 1000 * 0.5 * (cKDTree(pb).query(pa)[0].mean() + cKDTree(pa).query(pb)[0].mean())

def scene(d):
    d = Path(d); spec = json.loads((d / "1_build/scene_spec.json").read_text())
    st = json.loads((d / "6_settle/search/settle.json").read_text())
    return {o["iter"]: o for o in spec["objects"]}, st

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True); ap.add_argument("--variants", nargs="+", required=True)
ap.add_argument("--own-mask", type=Path, help="g_select.py output json (scores per run label)")
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()
B, bst = scene(a.base); bm = {k: world_mesh(o) for k, o in B.items()}
own = json.loads(a.own_mask.read_text()) if a.own_mask else {}
res = {"base": {"iou_start": bst["mean_iou_start_over_5_refs"], "iou_after": bst["mean_iou_after_settle_over_5_refs"],
                "moved": bst["n_moved_gt_2cm_from_start"]}, "variants": {}}
for v in a.variants:
    name, d = v.split("=", 1); V, vst = scene(d); objs = {}
    for k, o in V.items():
        if k not in B:
            objs[k] = {"label": o["label"], "note": "not in base"}; continue
        m, T = world_mesh(o); m0, T0 = bm[k]
        e0, e1 = np.sort(B[k]["obb_extents"]), np.sort(o["obb_extents"])
        objs[k] = {"label": o["label"], "chamfer_mm": round(chamfer_mm(m0, m), 1),
                   "box_change_pct": round(100 * float(np.max(np.abs(e1 / e0 - 1))), 1),
                   "pos_change_cm": round(100 * float(np.linalg.norm(T[:3, 3] - T0[:3, 3])), 1),
                   "rot_change_deg": round(float(np.degrees(R.from_matrix(T0[:3, :3].T @ T[:3, :3]).magnitude())), 1)}
    for k in B:
        if k not in V: objs[k] = {"label": B[k]["label"], "note": "missing in variant"}
    res["variants"][name] = {"objects": objs, "iou_start": vst["mean_iou_start_over_5_refs"],
                             "iou_after": vst["mean_iou_after_settle_over_5_refs"], "moved": vst["n_moved_gt_2cm_from_start"]}
res["own_mask"] = own
a.out.write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1)[:3000])

"""B2: how far each object's collider extends past its visual surface (rule fixed before measuring).

For every object of a scene spec (after f5_proxies.py): 20,000 points sampled on the collider surface (area-weighted
over all its hulls and boxes, object frame) and 100,000 on the visual mesh (x visual_scale); distance from each
collider point to the nearest visual point (KD-tree). Reported: mean, 95th percentile and max, mm.
Writes <out> JSON. CPU only (trimesh, scipy).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R


def collider_meshes(o):
    ms = []
    for h in o.get("hulls", []):
        m = trimesh.load(h["file"], force="mesh")
        m.apply_scale(np.asarray(h["scale"], float)) if np.ndim(h["scale"]) else m.apply_scale(h["scale"])
        ms.append(m)
    for b in o.get("collision_boxes", []):
        w, x, y, z = b["quat"]
        T = np.eye(4)
        T[:3, :3] = R.from_quat([x, y, z, w]).as_matrix()
        T[:3, 3] = b["pos"]
        ms.append(trimesh.creation.box(extents=2 * np.asarray(b["half"]), transform=T))
    return ms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    spec = json.loads(a.spec.read_text())
    rows = {}
    for i, o in enumerate(spec["objects"]):
        cm = collider_meshes(o)
        if not cm:
            rows[f"o{i}"] = {"label": o["label"], "status": "no collider"}
            continue
        col = trimesh.util.concatenate(cm)
        vis = trimesh.load(o["visual"], force="mesh")
        vis.apply_scale(o.get("visual_scale") or 1.0)
        pc, _ = trimesh.sample.sample_surface(col, 20000, seed=0)
        pv, _ = trimesh.sample.sample_surface(vis, 100000, seed=0)
        d, _ = cKDTree(pv).query(pc)
        rows[f"o{i}"] = {"label": o["label"], "n_parts": len(cm), "mean_mm": round(1000 * float(d.mean()), 1),
                         "p95_mm": round(1000 * float(np.percentile(d, 95)), 1), "max_mm": round(1000 * float(d.max()), 1)}
        print(f"o{i}", rows[f"o{i}"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"spec": str(a.spec), "objects": rows}, indent=1))


if __name__ == "__main__":
    main()

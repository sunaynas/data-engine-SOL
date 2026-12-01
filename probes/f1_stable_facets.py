"""Stable resting facets of each object's collision shape (convex hull of all its scaled hulls): a merged facet is
statically stable if the COM, projected along the facet normal, falls inside the facet polygon. For each object:
the angle between the spec pose's world-down (in the object frame) and the nearest stable facet's outward normal,
and that facet's area. Large angle = the object cannot rest the way the reconstruction poses it. trimesh/scipy only."""
import json, sys
from pathlib import Path
import numpy as np, trimesh
from matplotlib.path import Path as MP
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation as R


def stable(spec):
    out = {}
    for o in spec["objects"]:
        V = np.concatenate([trimesh.load(h["file"], force="mesh", process=False).vertices * np.asarray(h["scale"]) for h in o["hulls"]])
        ch = ConvexHull(V)
        com = np.asarray(o["inertial_pos"])
        w, x, y, z = o["init_quat_wxyz"]; Rm = R.from_quat([x, y, z, w]).as_matrix()
        down = Rm.T @ np.array([0, 0, -1.0])
        groups = {}
        for si, eq in enumerate(ch.equations):
            key = tuple(np.round(eq, 3))
            groups.setdefault(key, []).append(si)
        res = []
        for key, sis in groups.items():
            n = ch.equations[sis[0], :3]
            pts = V[np.unique(ch.simplices[sis].ravel())]
            e1 = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.9 else [0, 1, 0]); e1 /= np.linalg.norm(e1); e2 = np.cross(n, e1)
            P2 = np.c_[pts @ e1, pts @ e2]
            if len(P2) < 3:
                continue
            try:
                h = ConvexHull(P2)
            except Exception:
                continue
            c2 = np.array([com @ e1, com @ e2])
            poly = P2[h.vertices]
            if MP(poly).contains_point(c2):
                # margin: distance from COM projection to the polygon edge
                res.append((float(np.degrees(np.arccos(np.clip(n @ down, -1, 1)))), float(h.volume)))
        res.sort()
        out[o["label"]] = {"n_stable_facets": len(res),
                           "nearest": [{"angle_from_spec_down_deg": round(a, 1), "area_cm2": round(1e4 * ar, 1)} for a, ar in res[:3]]}
    return out


if __name__ == "__main__":
    print(json.dumps(stable(json.loads(Path(sys.argv[1]).read_text())), indent=1))

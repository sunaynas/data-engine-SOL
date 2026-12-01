"""Base tilt of each object at its spec pose, measured on the convex hull of all its (scaled) collision hulls:
  facet_below_com_tilt_deg  tilt from horizontal of the hull facet that a vertical ray from the COM exits through,
                            downward. That facet is what the object rests on; a non-zero tilt means it rocks onto it.
  com_inside_lowest_band     does the COM project inside the convex polygon of the hull vertices within 3 mm of the
                            lowest point (the footprint touching a horizontal support at the start pose)?
  lowest_band_offset_m       horizontal distance from the COM to that footprint's centroid.
trimesh/scipy only."""
import json, sys
from pathlib import Path
import numpy as np, trimesh
from matplotlib.path import Path as MP
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation as R


def tilts(spec):
    out = {}
    for o in spec["objects"]:
        w, x, y, z = o["init_quat_wxyz"]; Rm = R.from_quat([x, y, z, w]).as_matrix(); t = np.asarray(o["init_pos"])
        V = np.concatenate([trimesh.load(h["file"], force="mesh", process=False).vertices * np.asarray(h["scale"]) for h in o["hulls"]])
        Vw = V @ Rm.T + t
        ch = ConvexHull(Vw)
        com = Rm @ np.asarray(o["inertial_pos"]) + t
        best, tilt = np.inf, None
        for eq in ch.equations:  # n.x + d = 0, n outward
            n, d = eq[:3], eq[3]
            if n[2] >= -1e-6:
                continue
            lam = -(n @ com + d) / n[2]  # point com + lam*z on the facet plane; downward exit -> lam < 0, the largest
            if lam <= 0 and -lam < best:
                p = com + lam * np.array([0, 0, 1])
                if np.all(ch.equations[:, :3] @ p + ch.equations[:, 3] <= 1e-6):
                    best, tilt = -lam, float(np.degrees(np.arccos(-n[2])))
        band = Vw[Vw[:, 2] < Vw[:, 2].min() + 0.003]
        inside, off = None, float(np.linalg.norm(band[:, :2].mean(0) - com[:2]))
        if len(band) >= 3:
            try:
                hb = ConvexHull(band[:, :2]); inside = bool(MP(band[hb.vertices, :2]).contains_point(com[:2]))
            except Exception:
                inside = False
        out[o["label"]] = {"facet_below_com_tilt_deg": round(tilt, 1) if tilt is not None else None,
                           "com_inside_lowest_band": inside, "lowest_band_offset_m": round(off, 4)}
    return out


if __name__ == "__main__":
    print(json.dumps(tilts(json.loads(Path(sys.argv[1]).read_text())), indent=1))

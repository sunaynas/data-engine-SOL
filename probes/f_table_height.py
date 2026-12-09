"""Diagnostic (recon-fixes.md, error breakdown): the measured stereo table plane's height under each object vs the
level table box that d2c_stereo_spec.py builds at the median height of the table points. Same inputs and RANSAC as
d2c (np.random seeded 0 here). Also the object's stereo-top height above the plane. CPU, read-only."""
import argparse, json, sys
from pathlib import Path
import numpy as np
from scipy.ndimage import binary_erosion
sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import cam2base_matrix  # noqa: E402
from r3_env_fit import ransac_plane  # noqa: E402
from d2c_stereo_spec import backproject  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--scenes", nargs="+", required=True); ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args(); rows = []
for sc in a.scenes:
    np.random.seed(0)
    R = Path(f"runs/fix-eye/{sc}"); A = Path(f"runs/a5/{sc}/stereo"); ep = Path.home() / "vla-recon/droid" / sc.split("a5_", 1)[1]
    st = json.loads((A / "stereo.json").read_text()); meta = json.loads(next(ep.glob("metadata_*.json")).read_text())
    c2b = cam2base_matrix(np.asarray(json.loads((Path.home() / "vla-recon/droid/karlp/cam2base_extrinsics.json").read_text())[meta["uuid"]][st["serial"]]))
    depth = np.load(A / "depth_000.npy"); s = st["scale"]; fx, cx, fy, cy = st["K_full"]; K = [fx * s, cx * s, fy * s, cy * s]
    M = np.load(A / "masks.npz"); Hd, Wd = depth.shape
    rs = lambda m: m[np.ix_((np.arange(Hd) / s).astype(int).clip(0, m.shape[0] - 1), (np.arange(Wd) / s).astype(int).clip(0, m.shape[1] - 1))]
    tob = lambda P: P @ c2b[:3, :3].T + c2b[:3, 3]
    Pt = tob(backproject(depth, binary_erosion(rs(M["table"]), iterations=2), K))
    n, d, inl, rms = ransac_plane(Pt, 800, 0.01, lambda n: abs(n[2]) > 0.9)
    zplane = lambda xy: -(n[0] * xy[0] + n[1] * xy[1] + d) / n[2]
    fit = json.loads((R / "stereo-depthsnap/stereo_fit.json").read_text()); top = fit["table"]["top_z_base_m"]
    for key in ("object", "container"):
        P = tob(backproject(depth, binary_erosion(rs(M[key]), iterations=2), K)); c = np.median(P, 0)
        rows.append({"scene": sc, "mask": key, "plane_z_under_obj_minus_box_top_cm": round(100 * (zplane(c[:2]) - top), 2),
                     "stereo_top_above_plane_cm": round(100 * (np.quantile(P[:, 2], 0.95) - zplane(c[:2])), 2),
                     "table_tilt_deg": fit["table"]["tilt_from_base_z_deg"], "n_obj_pts": int(len(P))})
        print(rows[-1])
a.out.write_text(json.dumps(rows, indent=1))

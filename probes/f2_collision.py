"""Fix 2 (Dec 4): container collision shapes that keep the cavity open.

Two replacements for SimFoundry's CoACD hulls (threshold 0.05, <= 32 hulls, decimate, 60 verts/hull;
simfoundry/utils/asset_conversion_utils.py:732), applied to chosen objects of a scene_spec.json:
  coacd  finer CoACD on the object's visual mesh: --threshold, --max-hulls (other settings as SimFoundry's).
         Needs the `coacd` package (simfoundry env).
  boxes  surface voxels of the visual mesh (--voxel m) merged greedily into axis-aligned boxes in the mesh's own
         frame (runs along x, then grown along y, then z). Only the surface is voxelised, so the interior stays open;
         bars, base and walls each become thin boxes about one voxel thick. trimesh only.
Hull meshes / boxes are written in the object's mesh frame; the object's visual_scale (set by a snap) is applied.
Writes <out>/scene_spec.json and <out>/collision.json (method, params, per-object part count, time,
part-union volume vs the visual mesh's convex hull volume, and an open-cavity check: fraction of a grid of points
inside the visual mesh's convex hull but more than one voxel from its surface that lie inside some collision part).
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import trimesh


def greedy_boxes(occ):
    """merge a 3D boolean grid into boxes: list of (i0, j0, k0, i1, j1, k1) inclusive-exclusive."""
    occ = occ.copy()
    out = []
    X, Y, Z = occ.shape
    for k in range(Z):
        for j in range(Y):
            i = 0
            while i < X:
                if not occ[i, j, k]:
                    i += 1
                    continue
                i1 = i
                while i1 < X and occ[i1, j, k]:
                    i1 += 1
                j1 = j + 1
                while j1 < Y and occ[i:i1, j1, k].all():
                    j1 += 1
                k1 = k + 1
                while k1 < Z and occ[i:i1, j:j1, k1].all():
                    k1 += 1
                occ[i:i1, j:j1, k:k1] = False
                out.append((i, j, k, i1, j1, k1))
                i = i1
    return out


def cavity_check(vis, parts_contains, voxel):
    """fraction of interior-of-convex-hull points far from the visual surface that are inside the collision parts."""
    ch = vis.convex_hull
    lo, hi = ch.bounds
    g = np.stack(np.meshgrid(*[np.arange(lo[a] + voxel / 2, hi[a], voxel) for a in range(3)], indexing="ij"), -1).reshape(-1, 3)
    g = g[ch.contains(g)]
    if len(g) == 0:
        return None, 0
    dist = np.abs(trimesh.proximity.signed_distance(vis, g)) if len(g) < 40000 else None
    if dist is None:
        g = g[np.random.default_rng(0).choice(len(g), 40000, replace=False)]
        dist = np.abs(trimesh.proximity.signed_distance(vis, g))
    free = g[dist > 1.5 * voxel]
    if len(free) == 0:
        return None, 0
    return float(parts_contains(free).mean()), int(len(free))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--objects", required=True, nargs="+", help="body names o<i> to replace")
    ap.add_argument("--method", choices=["coacd", "boxes", "original"], required=True)
    ap.add_argument("--threshold", type=float, default=0.02)
    ap.add_argument("--max-hulls", type=int, default=128)
    ap.add_argument("--voxel", type=float, default=0.01)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    report = {"method": args.method, "source_spec": str(args.spec), "objects": {}}
    if args.method == "coacd":
        import coacd
        report["params"] = {"threshold": args.threshold, "max_convex_hull": args.max_hulls, "decimate": True,
                            "max_ch_vertex": 60, "coacd_version": "1.0.14"}
    else:
        report["params"] = {"voxel_m": args.voxel}
    for body in args.objects:
        i = int(body[1:])
        o = spec["objects"][i]
        vs = o.get("visual_scale", 1.0)
        vis = trimesh.load(o["visual"], force="mesh")
        vis.apply_scale(vs)
        old_n = len(o["hulls"])
        t0 = time.perf_counter()
        d = args.out / f"{body}_{args.method}"
        d.mkdir(exist_ok=True)
        if args.method == "original":
            hulls = [trimesh.load(h["file"], force="mesh", process=False).apply_scale(h["scale"]) for h in o["hulls"]]
            hulls = [h if h.is_volume else h.convex_hull for h in hulls]
            contains = lambda P: np.any([h.contains(P) for h in hulls], axis=0)
            vol = float(sum(h.volume for h in hulls))
        elif args.method == "coacd":
            res = coacd.run_coacd(coacd.Mesh(vis.vertices, vis.faces), threshold=args.threshold,
                                  max_convex_hull=args.max_hulls, decimate=True, max_ch_vertex=60)
            hulls = []
            for k, (v, f) in enumerate(res):
                h = trimesh.Trimesh(v, f, process=False)
                if not h.is_volume:
                    h = h.convex_hull
                h.export(d / f"hull_{k:03d}.obj")
                hulls.append(h)
            o["hulls"] = [{"file": str((d / f"hull_{k:03d}.obj").resolve()), "scale": [1.0, 1.0, 1.0]} for k in range(len(hulls))]
            contains = lambda P: np.any([h.contains(P) for h in hulls], axis=0)
            vol = float(sum(h.volume for h in hulls))
            o.pop("collision_boxes", None)
        else:
            vg = vis.voxelized(args.voxel)  # surface voxels only (no fill)
            occ = vg.matrix
            boxes = greedy_boxes(occ)
            T = vg.transform  # index -> mesh frame (voxel centres)
            pitch = float(T[0, 0])
            origin = T[:3, 3]
            geoms = []
            for (i0, j0, k0, i1, j1, k1) in boxes:
                lo = origin + (np.array([i0, j0, k0]) - 0.5) * pitch
                hi = origin + (np.array([i1, j1, k1]) - 0.5) * pitch
                geoms.append({"pos": ((lo + hi) / 2).tolist(), "half": ((hi - lo) / 2).tolist()})
            o["hulls"] = []
            o["collision_boxes"] = geoms
            B = np.array([[*g["pos"], *g["half"]] for g in geoms])
            contains = lambda P: np.any(np.all(np.abs(P[:, None, :] - B[None, :, :3]) <= B[None, :, 3:], -1), 1)
            vol = float(np.sum(np.prod(2 * B[:, 3:], 1)))
        dt = time.perf_counter() - t0
        frac, n_free = cavity_check(vis, contains, max(args.voxel, 0.01))
        report["objects"][body] = {"label": o["label"], "parts_before": old_n,
                                   "parts_after": len(o["hulls"]) or len(o.get("collision_boxes", [])),
                                   "time_s": round(dt, 1), "parts_volume_cm3": round(vol * 1e6, 1),
                                   "visual_convex_hull_volume_cm3": round(vis.convex_hull.volume * 1e6, 1),
                                   "free_interior_points": n_free,
                                   "free_interior_fraction_filled": None if frac is None else round(frac, 3)}
        print(body, report["objects"][body])
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    (args.out / "collision.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

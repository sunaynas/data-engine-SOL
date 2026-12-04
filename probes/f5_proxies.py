"""Reconstructed look, simple physics: replace each object's CoACD hulls with a collision proxy fitted to its visual
mesh, and level objects that are meant to rest flat. The visual mesh (and texture) is unchanged.

Rules (fixed before any result was seen):
  proxy   the visual mesh's oriented bounding box (trimesh, x visual_scale), one box. Containers get an open tray
          instead. Container (default, from geometry, no labels): the mesh floor (below) lies at least
          max(--cavity-min-m, --cavity-min-frac x height) under the box top, i.e. the main upward-facing inner surface
          is sunk below the rim (a rack's deck, a wok's bottom); a solid object's main upward surface is its top.
          (--containers LABEL ... switches to the old label list; not used by the general pipeline.) The tray is a base that is solid from the OBB bottom up to the mesh's floor (the
          1 cm height bin with the most upward-facing surface area in the inner 60% of the footprint, e.g. a rack's
          grid deck) + --wall/2, plus four --wall m walls on the side faces, full height (keeps the cavity open).
  level   the OBB axis closest to world z: if its tilt from vertical is <= --level-max-deg, the object is rotated
          about its centre of mass by the smallest rotation that makes that axis vertical. Larger tilts (an object
          leaning on a wall) are left as reconstructed. Mass and inertia are unchanged.
  size    objects whose largest OBB extent is under --min-extent-m (default 3 cm, the smallest object this
          pick-and-place pipeline would act on; set Dec 3 after seeing two tiny detections on EPIC 1096) are removed
          from the scene and listed in proxies.json "discarded" with their SimFoundry iter (never dropped silently).
          Remaining objects are renumbered o0.. in order.
  --proxy hull  non-containers collide with the convex hull of the visual mesh instead of its OBB (Dec 3, §6g: a box
          around a dome overlaps whatever rests on the dome).
Writes <out>/scene_spec.json and <out>/proxies.json. trimesh only (MuJoCo runs in f1_settle.py, robosuite #798).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation as R


def q2R(q):
    w, x, y, z = q
    return R.from_quat([x, y, z, w]).as_matrix()


def R2q(Rm):
    x, y, z, w = R.from_matrix(Rm).as_quat()
    return [w, x, y, z]


def rot_between(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if np.linalg.norm(v) < 1e-12:
        return np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def tray_or_solid(mesh, T, e, Rw, wall, cavity_min_m, cavity_min_frac, container_override=None):
    """container test and open-tray boxes for a mesh already scaled to its size, OBB (T, e) in the object frame, object
    rotation Rw in world. Returns (container, boxes, floor_above_bottom, cavity_depth, k = OBB axis closest to world z).
    Shared by f5_proxies.main and w2_multiview_fit (so the fit's overlap check uses the colliders physics will use)."""
    z = np.array([0, 0, 1.0])
    A = Rw @ T[:3, :3]
    k = int(np.argmax(np.abs(A.T @ z)))
    s_down = -np.sign(A[:, k] @ z) or -1.0  # OBB-local sign along axis k that points down in world
    qb = R2q(T[:3, :3])
    c = T[:3, 3]
    ax = T[:3, :3]
    boxes = []
    t = wall
    half = e / 2
    # floor height: along the down axis, the 1 cm bin with the most upward-facing visual surface area inside the
    # inner 60% of the footprint (a rack's grid deck, a wok's bottom; a solid object's top); default = the box top
    pts, fidx = trimesh.sample.sample_surface(mesh, 40000, seed=0)
    loc = (pts - c) @ ax  # OBB-local coordinates
    nl = mesh.face_normals[fidx] @ ax
    others = [j for j in range(3) if j != k]
    inner = np.all([np.abs(loc[:, j]) < 0.6 * half[j] for j in others], axis=0)
    upf = inner & (-s_down * nl[:, k] > 0.9)  # normal points up in world
    h = -s_down * loc[:, k]  # height above the box centre, world-up positive
    floor_h = half[k]
    if upf.sum() > 50:
        bins = np.arange(-half[k], half[k] + 0.01, 0.01)
        cnt, _ = np.histogram(h[upf], bins)
        b = int(np.argmax(cnt))
        floor_h = float(np.median(h[upf][(h[upf] >= bins[b]) & (h[upf] < bins[b + 1])]))
    cavity = float(half[k] - floor_h)  # how far the floor is sunk below the box top
    if container_override is not None:
        container = container_override
    else:
        container = cavity >= max(cavity_min_m, cavity_min_frac * e[k])
    floor = None
    if container:
        floor = round(float(floor_h + half[k]), 4)  # above the box bottom
        hb = half.copy()
        hb[k] = (floor_h + half[k]) / 2 + t / 2  # solid from the box bottom up to the floor
        boxes.append({"pos": (c + s_down * (half[k] - hb[k]) * ax[:, k]).tolist(), "half": hb.tolist(), "quat": qb})
        for j in range(3):
            if j == k:
                continue
            for sg in (-1, 1):
                hw = half.copy()
                hw[j] = t / 2
                boxes.append({"pos": (c + sg * (half[j] - t / 2) * ax[:, j]).tolist(), "half": hw.tolist(), "quat": qb})
    return container, boxes, floor, cavity, k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--containers", nargs="*", default=None, help="label list override; default: geometric test")
    ap.add_argument("--cavity-min-m", type=float, default=0.02)
    ap.add_argument("--cavity-min-frac", type=float, default=0.25)
    ap.add_argument("--wall", type=float, default=0.01)
    ap.add_argument("--level-max-deg", type=float, default=30.0)
    ap.add_argument("--no-level", action="store_true")
    ap.add_argument("--min-extent-m", type=float, default=0.03)
    ap.add_argument("--proxy", choices=["box", "hull"], default="box",
                    help="non-containers: OBB box, or the convex hull of the visual mesh (as REST3D/SimuScene collide)")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    rep = {"rules": {"wall_m": args.wall, "level_max_deg": None if args.no_level else args.level_max_deg,
                     "containers": args.containers or "geometric",
                     "cavity_min_m": args.cavity_min_m, "cavity_min_frac": args.cavity_min_frac,
                     "min_extent_m": args.min_extent_m, "proxy": args.proxy}, "objects": {}, "discarded": []}
    kept = []
    z = np.array([0, 0, 1.0])
    for i, o in enumerate(spec["objects"]):
        vs = o.get("visual_scale", 1.0)
        mesh = trimesh.load(o["visual"], force="mesh")
        mesh.apply_scale(vs)
        obb = mesh.bounding_box_oriented
        T = np.asarray(obb.primitive.transform)  # OBB in the object frame
        e = np.asarray(obb.primitive.extents)
        if e.max() < args.min_extent_m:
            rep["discarded"].append({"iter": o.get("iter"), "label": o["label"], "branch": "discarded",
                                     "reason": f"largest extent {e.max():.4f} m < {args.min_extent_m} m",
                                     "obb_extents_m": np.round(np.sort(e)[::-1], 4).tolist()})
            print("discarded", rep["discarded"][-1])
            continue
        Rw, pw = q2R(o["init_quat_wxyz"]), np.asarray(o["init_pos"])
        A = Rw @ T[:3, :3]  # OBB axes in world
        k = int(np.argmax(np.abs(A.T @ z)))
        up_axis = A[:, k] * np.sign(A[:, k] @ z)
        tilt = float(np.degrees(np.arccos(np.clip(up_axis @ z, -1, 1))))
        levelled = (not args.no_level) and tilt <= args.level_max_deg
        if levelled:
            Rl = rot_between(up_axis, z)
            com = Rw @ np.asarray(o["inertial_pos"]) + pw
            pw = com + Rl @ (pw - com)
            Rw = Rl @ Rw
            o["init_pos"], o["init_quat_wxyz"] = pw.tolist(), R2q(Rw)
        container, boxes, floor, cavity, k = tray_or_solid(
            mesh, T, e, Rw, args.wall, args.cavity_min_m, args.cavity_min_frac,
            None if args.containers is None else o["label"] in args.containers)
        qb = R2q(T[:3, :3])
        c = T[:3, 3]
        hulls = []
        if not container and args.proxy == "hull":
            hp = (args.out / f"hull_{o.get('iter', i)}.obj").resolve()
            mesh.convex_hull.export(hp)  # visual_scale already applied above
            hulls = [{"file": str(hp), "scale": [1.0, 1.0, 1.0]}]
        elif not container:
            boxes.append({"pos": c.tolist(), "half": (e / 2).tolist(), "quat": qb})
        o["hulls"] = hulls
        o["collision_boxes"] = boxes
        rep["objects"][f"o{len(kept)}"] = {"iter": o.get("iter"), "label": o["label"], "proxy": "open tray" if container else ("convex hull" if hulls else "box"),
                                   "obb_extents_m": np.round(np.sort(e)[::-1], 4).tolist(),
                                   "up_axis_tilt_deg": round(tilt, 1), "levelled": levelled, "n_boxes": len(boxes),
                                   "tray_floor_above_bottom_m": floor,
                                   "cavity_depth_m": round(cavity, 4), "height_m": round(float(e[k]), 4)}
        print(rep["objects"][f"o{len(kept)}"])
        kept.append(o)
    spec["objects"] = kept
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    (args.out / "proxies.json").write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()

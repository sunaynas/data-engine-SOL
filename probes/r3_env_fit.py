"""Task R3 fallback (SceneRig blocked): fit the counter top and wall(s) from SimFoundry's own frame depth,
as static box colliders for MuJoCo.

Mesh/point work only (numpy + trimesh for PLY loading). The MuJoCo half is probes/r1_settle.py, run in a
separate process (robosuite #798).

Reads:
  <scene>/s4_frame/image_<idx>_pc_denoised.ply   frame point cloud, camera frame (from SimFoundry's DA3 metric depth)
  <scene>/s4_frame/image_<idx>_cam2world.npy     camera -> world (world z up, counter plane z = 0)
  <base-run>/scene_spec.json                      the R1 SimFoundry scene (objects, camera)
Writes <out>/scene_spec.json = base spec + "supports" (counter box, wall boxes), support.type = "counter_box"
so r1_settle.py adds no infinite plane; <out>/env_fit.json (all fit diagnostics); <out>/env_fit_topdown.png,
<out>/env_fit_points_px.npz (labelled points projected to the image, for the overlay figure).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh

rng = np.random.default_rng(0)


def ransac_plane(P, n_iter, tol, normal_ok):
    """best plane (n, d) with n.p + d = 0 among candidates whose normal passes normal_ok; returns inlier mask."""
    best, best_mask = None, None
    for _ in range(n_iter):
        s = P[rng.choice(len(P), 3, replace=False)]
        n = np.cross(s[1] - s[0], s[2] - s[0])
        nn = np.linalg.norm(n)
        if nn < 1e-9:
            continue
        n /= nn
        if not normal_ok(n):
            continue
        d = -n @ s[0]
        mask = np.abs(P @ n + d) < tol
        if best_mask is None or mask.sum() > best_mask.sum():
            best, best_mask = (n, d), mask
    # least-squares refit on inliers
    Q = P[best_mask]
    c = Q.mean(0)
    n = np.linalg.svd(Q - c, full_matrices=False)[2][-1]  # reduced SVD: same normal, no N x N U
    if n @ best[0] < 0:
        n = -n
    d = -n @ c
    mask = np.abs(P @ n + d) < tol
    return n, d, mask, float(np.sqrt(np.mean((Q @ n + d) ** 2)))


def components_2d(xy, cell, min_cells):
    """indices of points in every 4-connected occupancy-grid component with >= min_cells cells; sizes of all."""
    ij = np.floor((xy - xy.min(0)) / cell).astype(int)
    occ = {}
    for k, key in enumerate(map(tuple, ij)):
        occ.setdefault(key, []).append(k)
    seen, comps = set(), []
    for start in occ:
        if start in seen:
            continue
        comp, stack = [], [start]
        seen.add(start)
        while stack:
            c = stack.pop()
            comp.append(c)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (c[0] + dx, c[1] + dy)
                if nb in occ and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        comps.append(comp)
    kept = [c for c in comps if len(c) >= min_cells]
    idx = np.concatenate([np.concatenate([occ[c] for c in comp]) for comp in kept])
    return idx, sorted([len(c) for c in comps], reverse=True)


def components_list(xy, cell, min_cells):
    """index arrays of each 4-connected occupancy-grid component with >= min_cells cells, largest first."""
    ij = np.floor((xy - xy.min(0)) / cell).astype(int)
    occ = {}
    for k, key in enumerate(map(tuple, ij)):
        occ.setdefault(key, []).append(k)
    seen, comps = set(), []
    for start in occ:
        if start in seen:
            continue
        comp, stack = [], [start]
        seen.add(start)
        while stack:
            c = stack.pop()
            comp.append(c)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (c[0] + dx, c[1] + dy)
                if nb in occ and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        if len(comp) >= min_cells:
            comps.append(np.concatenate([occ[c] for c in comp]))
    return sorted(comps, key=len, reverse=True)


def largest_component_2d(xy, cell):
    """keep points in the largest 4-connected component of a 2D occupancy grid."""
    ij = np.floor((xy - xy.min(0)) / cell).astype(int)
    occ = {}
    for k, key in enumerate(map(tuple, ij)):
        occ.setdefault(key, []).append(k)
    seen, best = set(), []
    for start in occ:
        if start in seen:
            continue
        comp, stack = [], [start]
        seen.add(start)
        while stack:
            c = stack.pop()
            comp.append(c)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (c[0] + dx, c[1] + dy)
                if nb in occ and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        if len(comp) > len(best):
            best = comp
    idx = np.concatenate([occ[c] for c in best])
    return idx, len(best), len(occ)


def min_area_rect(xy):
    """minimum-area bounding rectangle of 2D points: center, (half_w, half_h), angle (rad) of the first axis."""
    from scipy.spatial import ConvexHull
    H = xy[ConvexHull(xy).vertices]
    best = None
    for k in range(len(H)):
        e = H[(k + 1) % len(H)] - H[k]
        a = np.arctan2(e[1], e[0])
        Rm = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        r = H @ Rm.T
        lo, hi = r.min(0), r.max(0)
        area = np.prod(hi - lo)
        if best is None or area < best[0]:
            ctr = Rm.T @ ((lo + hi) / 2)
            best = (area, ctr, (hi - lo) / 2, a)
    return best[1], best[2], best[3]


def quat_wxyz_from_R(Rm):
    from scipy.spatial.transform import Rotation as R
    q = R.from_matrix(Rm).as_quat()
    return [q[3], q[0], q[1], q[2]]


def box_xml(name, pos, Rm, half, rgba):
    q = quat_wxyz_from_R(Rm)
    return (f'<geom name="{name}" type="box" pos="{pos[0]:.4f} {pos[1]:.4f} {pos[2]:.4f}" '
            f'quat="{q[0]:.5f} {q[1]:.5f} {q[2]:.5f} {q[3]:.5f}" size="{half[0]:.4f} {half[1]:.4f} {half[2]:.4f}" '
            f'rgba="{rgba}" friction="0.8 0.005 0.0001"/>')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-run", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--counter-tol", type=float, default=0.02, help="m, distance band to the refitted counter plane")
    ap.add_argument("--min-counter-cells", type=int, default=15, help="2 cm cells; smaller counter patches are dropped")
    ap.add_argument("--wall-tol", type=float, default=0.015, help="m, RANSAC inlier distance for walls")
    ap.add_argument("--max-walls", type=int, default=2)
    ap.add_argument("--min-wall-pts", type=int, default=3000)
    ap.add_argument("--thick", type=float, default=0.04, help="m, collider slab thickness (behind the surface)")
    ap.add_argument("--masks", type=Path, help="env_masks.npz from r3_env_masks.py (counter, wall masks at frame res)")
    ap.add_argument("--max-shelves", type=int, default=1, help="extra horizontal supports inside the counter mask")
    ap.add_argument("--back-strip", type=float, default=0.12, help="m, assumed counter strip in front of each wall")
    ap.add_argument("--floor-min-drop", type=float, default=0.4, help="m below the counter where floor points are searched")
    ap.add_argument("--min-shelf-pts", type=int, default=2000)
    ap.add_argument("--support-from-depth", action="store_true",
                    help="horizontal supports from every depth point not under an object (stage-5 masks) or the person "
                         "(masks 'hand'), instead of a SAM 3 counter mask (general pipeline)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    base = json.loads((args.base_run / "scene_spec.json").read_text())
    sd, idx = Path(base["scene_dir"]), base["img_idx"]
    c2w = np.load(sd / f"s4_frame/image_{idx}_cam2world.npy")
    assert np.allclose(c2w, np.asarray(base["cam2world"]))
    Pc = np.asarray(trimesh.load(sd / f"s4_frame/image_{idx}_pc_denoised.ply").vertices)
    Pw = Pc @ c2w[:3, :3].T + c2w[:3, 3]
    labels = np.zeros(len(Pw), dtype=np.int8)  # 0 other, 1 counter, 2.. walls
    fit = {"n_points": int(len(Pw)), "source": "s4_frame/image_%d_pc_denoised.ply (SimFoundry DA3 metric depth)" % idx}

    # optional SAM 3 surface masks (probes/r3_env_masks.py): restrict each fit to the points whose pixel lies in its mask
    in_mask = {"counter": np.ones(len(Pw), bool), "wall": np.ones(len(Pw), bool)}
    if args.masks:
        mz = np.load(args.masks)
        K = np.asarray(base["K_448x252"])
        Hm, Wm = mz["counter"].shape
        uvz = Pc @ K.T
        uv = uvz[:, :2] / uvz[:, 2:3] * np.array([Wm / 448.0, Hm / 252.0])
        ui = np.clip(np.round(uv[:, 0]).astype(int), 0, Wm - 1)
        vi = np.clip(np.round(uv[:, 1]).astype(int), 0, Hm - 1)
        inside = (uv[:, 0] >= 0) & (uv[:, 0] < Wm) & (uv[:, 1] >= 0) & (uv[:, 1] < Hm)
        for k in in_mask:
            in_mask[k] = inside & mz[k][vi, ui]
        if args.support_from_depth:
            from PIL import Image
            from scipy.ndimage import binary_dilation
            from g_background import frame_crop_box
            excl = np.zeros((252, 448), bool)
            for f in (sd / "s5_scene/removal_mask").glob("iter_*.png"):
                mp = Image.open(f).convert("L")
                excl |= np.asarray(mp.crop(frame_crop_box(*mp.size)).resize((448, 252), Image.BILINEAR)) > 127
            if "hand" in mz.files:
                excl |= np.asarray(Image.fromarray(mz["hand"].astype(np.uint8) * 255).resize((448, 252), Image.BILINEAR)) > 127
            excl = binary_dilation(excl, iterations=3)
            u4 = np.clip(np.round(uvz[:, 0] / uvz[:, 2]).astype(int), 0, 447)
            v4 = np.clip(np.round(uvz[:, 1] / uvz[:, 2]).astype(int), 0, 251)
            in_mask["counter"] = ~excl[v4, u4]
            fit["support_from_depth"] = {"excluded_px_objects_and_person": int(excl.sum())}
        fit["masks"] = {"file": str(args.masks), "points_in_counter_mask": int(in_mask["counter"].sum()),
                        "points_in_wall_mask": int(in_mask["wall"].sum())}

    # 1) counter: check the z=0 plane against a fresh RANSAC fit among near-horizontal planes close to z=0
    near = (np.abs(Pw[:, 2]) < 0.05) & in_mask["counter"]
    n, d, _, rms = ransac_plane(Pw[near], 400, args.counter_tol, lambda n: abs(n[2]) > 0.95)
    tilt = float(np.degrees(np.arccos(abs(n[2]))))
    z0 = float(-d / n[2])
    fit["counter_plane_check"] = {"refit_normal": n.round(4).tolist(), "tilt_deg_vs_world_z": round(tilt, 2),
                                  "refit_z_at_origin_m": round(z0, 4), "rms_m": round(rms, 4)}
    # inliers against the refitted (slightly tilted) plane; the collider top stays at z = 0, where SimFoundry put the objects
    cmask = (np.abs(Pw @ n + d) < args.counter_tol) & in_mask["counter"]
    cidx = np.flatnonzero(cmask)
    # one box per connected patch (2 cm grid, >= min cells), so separate surfaces at the same height (counter vs a
    # trolley shelf) keep their own edges instead of one rectangle spanning the gap between them
    patches = components_list(Pw[cidx, :2], 0.02, args.min_counter_cells)
    supports, fit["counter_patches"] = [], []
    for p_i, pidx in enumerate(patches):
        pidx = cidx[pidx]
        labels[pidx] = 1
        ctr, half, ang = min_area_rect(Pw[pidx, :2])
        Rz = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
        supports.append({"name": f"counter{p_i}", "xml": box_xml(f"counter{p_i}", [ctr[0], ctr[1], -args.thick / 2], Rz,
                                                                 [half[0], half[1], args.thick / 2], "0.55 0.5 0.45 1")})
        fit["counter_patches"].append({"n_inliers": int(len(pidx)), "center_xy_m": np.round(ctr, 4).tolist(),
                                       "size_m": np.round(2 * half, 4).tolist(),
                                       "yaw_deg": round(float(np.degrees(ang)), 2), "top_z_m": 0.0})
    cidx = np.flatnonzero(labels == 1)
    fit["counter"] = {"n_inliers": int(len(cidx)), "n_patches": len(patches), "inlier_band_m": args.counter_tol,
                      "note": "each patch's extent = min-area rectangle of its visible counter points inside the SAM 3 "
                              "counter mask; parts hidden by objects or outside the frame are not observed"}
    ctr, half, ang = min_area_rect(Pw[cidx, :2])  # overall, for the top-down plot only
    Rz = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])

    # 1b) further horizontal supports inside the counter mask (e.g. a shelf at another height), each its own box
    fit["shelves"] = []
    for s_i in range(args.max_shelves):
        rest_h = np.flatnonzero((labels == 0) & in_mask["counter"] & (np.abs(Pw[:, 2]) > args.counter_tol))
        if len(rest_h) < args.min_shelf_pts:
            break
        n2, d2, m2, rms2 = ransac_plane(Pw[rest_h], 600, args.counter_tol, lambda n: abs(n[2]) > 0.95)
        sidx = rest_h[m2]
        if len(sidx) < args.min_shelf_pts:
            fit["shelves"].append({"rejected": True, "n_inliers": int(len(sidx))})
            break
        keep, comp = largest_component_2d(Pw[sidx, :2], 0.02)[:2]
        sidx = sidx[keep]
        if len(sidx) < args.min_shelf_pts:
            fit["shelves"].append({"rejected": True, "n_inliers_largest_patch": int(len(sidx))})
            break
        labels[sidx] = 10 + s_i
        sc, sh, sa = min_area_rect(Pw[sidx, :2])
        top = float(np.median(Pw[sidx, 2]))
        Rs = np.array([[np.cos(sa), -np.sin(sa), 0], [np.sin(sa), np.cos(sa), 0], [0, 0, 1]])
        supports.append({"name": f"shelf{s_i}", "xml": box_xml(f"shelf{s_i}", [sc[0], sc[1], top - args.thick / 2], Rs,
                                                               [sh[0], sh[1], args.thick / 2], "0.85 0.85 0.85 1")})
        fit["shelves"].append({"n_inliers": int(len(sidx)), "top_z_m": round(top, 4),
                               "tilt_deg": round(float(np.degrees(np.arccos(abs(n2[2])))), 2), "rms_m": round(rms2, 4),
                               "center_xy_m": np.round(sc, 4).tolist(), "size_m": np.round(2 * sh, 4).tolist()})

    # 2) walls: near-vertical planes among points clearly above the counter (inside the wall mask, if given)
    rest = np.flatnonzero((labels == 0) & (Pw[:, 2] > 0.02) & in_mask["wall"])
    fit["walls"] = []
    for w in range(args.max_walls):
        if len(rest) < args.min_wall_pts:
            break
        P = Pw[rest]
        n, d, mask, rms = ransac_plane(P, 1500, args.wall_tol, lambda n: abs(n[2]) < 0.17)
        widx = rest[mask]
        if len(widx) < args.min_wall_pts:
            fit["walls"].append({"rejected": True, "n_inliers": int(len(widx))})
            break
        # orient normal toward the camera (wall faces the scene)
        cam = c2w[:3, 3]
        if n @ cam + d < 0:
            n, d = -n, -d
        # largest connected component in wall coordinates (u along wall, z up)
        u_axis = np.cross([0, 0, 1], n)
        u_axis /= np.linalg.norm(u_axis)
        uz = np.c_[Pw[widx] @ u_axis, Pw[widx, 2]]
        keep, n_cells, n_cells_all = largest_component_2d(uz, 0.02)
        widx = widx[keep]
        if len(widx) < args.min_wall_pts:  # after keeping its largest connected patch
            fit["walls"].append({"rejected": True, "n_inliers_largest_patch": int(len(widx)), "normal": n.round(4).tolist()})
            break
        labels[widx] = 2 + w
        uz = np.c_[Pw[widx] @ u_axis, Pw[widx, 2]]
        lo, hi = uz.min(0), uz.max(0)
        lo[1] = min(lo[1], 0.0)  # wall runs down to the counter
        on_plane = Pw[widx].mean(0)
        on_plane = on_plane - (on_plane @ n + d) * n
        u_c = (lo[0] + hi[0]) / 2
        base_pt = on_plane + (u_c - on_plane @ u_axis) * u_axis
        center = base_pt.copy()
        center[2] = (lo[1] + hi[1]) / 2
        center = center - n * args.thick / 2  # slab sits behind the visible surface
        n_h = n - n[2] * np.array([0, 0, 1])
        n_h /= np.linalg.norm(n_h)
        Rw = np.c_[u_axis, n_h, [0, 0, 1]]  # box x along wall, y through it, z up
        if np.linalg.det(Rw) < 0:  # keep it right-handed; the box is symmetric along x
            Rw[:, 0] = -Rw[:, 0]
        half_w = [(hi[0] - lo[0]) / 2, args.thick / 2, (hi[1] - lo[1]) / 2]
        supports.append({"name": f"wall{w}", "xml": box_xml(f"wall{w}", center, Rw, half_w, "0.75 0.73 0.68 1")})
        # Assumption, not observed: the counter runs back to the foot of the wall (the strip right in front of the
        # backsplash is hidden behind objects in this view). A counter-height strip of BACK_STRIP m along the wall.
        strip_c = base_pt + n_h * (args.back_strip / 2)
        strip_c[2] = -args.thick / 2
        supports.append({"name": f"counter_back{w}", "xml": box_xml(
            f"counter_back{w}", strip_c, Rw, [(hi[0] - lo[0]) / 2, args.back_strip / 2, args.thick / 2], "0.55 0.5 0.45 1")})
        fit["walls"].append({"n_inliers": int(len(widx)), "normal": n.round(4).tolist(), "plane_d": round(float(d), 5),
                             "tilt_from_vertical_deg": round(float(np.degrees(np.arcsin(abs(n[2])))), 2),
                             "angle_to_counter_deg": round(float(np.degrees(np.arccos(abs(n[2])))), 2),
                             "rms_m": round(rms, 4), "length_m": round(float(hi[0] - lo[0]), 4),
                             "height_m": round(float(hi[1] - lo[1]), 4), "z_range_m": [round(float(lo[1]), 4), round(float(hi[1]), 4)],
                             "dist_from_world_origin_m": round(float(abs(d)), 4)})
        rest = np.flatnonzero((labels == 0) & (Pw[:, 2] > 0.02) & in_mask["wall"])

    # 3) floor: a near-horizontal plane well below the counter (no mask: SAM 3 floor masks were not needed for one plane).
    #    Infinite plane, so an object that leaves a support lands instead of falling forever.
    low = np.flatnonzero(Pw[:, 2] < -args.floor_min_drop)
    if len(low) >= args.min_shelf_pts:
        nf, df, mf, rmsf = ransac_plane(Pw[low], 600, 0.02, lambda n: abs(n[2]) > 0.95)
        fz = float(np.median(Pw[low[mf], 2]))
        labels[low[mf]] = 20
        supports.append({"name": "floor", "xml": f'<geom name="floor" type="plane" pos="0 0 {fz:.4f}" size="5 5 0.1" '
                                                 f'rgba="0.6 0.45 0.3 1" friction="0.8 0.005 0.0001"/>'})
        fit["floor"] = {"n_inliers": int(mf.sum()), "z_m": round(fz, 4), "rms_m": round(rmsf, 4),
                        "tilt_deg": round(float(np.degrees(np.arccos(abs(nf[2])))), 2)}
    else:
        fit["floor"] = {"rejected": True, "n_points_below": int(len(low))}

    # object-to-wall clearance (initial object centres)
    walls_ok = [w for w in fit["walls"] if not w.get("rejected")]
    fit["object_centre_to_wall_m"] = {
        o["label"]: [round(float(np.asarray(w["normal"]) @ np.asarray(o["init_pos"]) + w["plane_d"]), 4) for w in walls_ok]
        for o in base["objects"]}
    spec = dict(base)
    spec["supports"] = supports
    spec["support"] = {"type": "counter_box", "z": 0.0,
                       "source": "counter box + walls fitted to SimFoundry frame depth (probes/r3_env_fit.py)"}
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    (args.out / "env_fit.json").write_text(json.dumps(fit, indent=1))

    # labelled points in pixels (for the overlay; drawn by the render process)
    K = np.asarray(base["K_448x252"])
    uv = (Pc @ K.T)
    uv = uv[:, :2] / uv[:, 2:3]
    np.savez_compressed(args.out / "env_fit_points_px.npz", uv=uv.astype(np.float32), labels=labels, K_res="448x252")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 6))
    cols = {0: "#bbbbbb", 1: "#2b5f9e", 2: "#b4531a", 3: "#7a3fa0", 10: "#2e8b57", 11: "#88aa22"}
    sub = rng.choice(len(Pw), min(40000, len(Pw)), replace=False)
    for lab in sorted(set(labels[sub].tolist())):
        s = sub[labels[sub] == lab]
        ax.scatter(Pw[s, 0], Pw[s, 1], s=0.3, c=cols.get(int(lab), "k"),
                   label={0: "other", 1: "counter inliers", 2: "wall 0", 3: "wall 1", 10: "shelf 0", 11: "shelf 1"}.get(int(lab)))
    for o in base["objects"]:
        ax.plot(o["init_pos"][0], o["init_pos"][1], "k+", ms=10)
        ax.annotate(o["label"], o["init_pos"][:2], fontsize=7)
    for p_i, p in enumerate(fit["counter_patches"]):
        hx, hy = np.asarray(p["size_m"]) / 2
        a = np.radians(p["yaw_deg"])
        Rp = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        corners = np.array([[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy], [-hx, -hy]]) @ Rp.T + np.asarray(p["center_xy_m"])
        ax.plot(corners[:, 0], corners[:, 1], "-", c="#2b5f9e", lw=1.5, label="counter boxes" if p_i == 0 else None)
    ax.set_aspect("equal")
    ax.set_xlabel("world x (m)")
    ax.set_ylabel("world y (m)")
    ax.set_title("Frame 1096: depth points (top view), fitted counter and walls")
    ax.legend(markerscale=10, fontsize=7, loc="best")
    fig.tight_layout()
    fig.savefig(args.out / "env_fit_topdown.png", dpi=130)
    print(json.dumps(fit, indent=1))


if __name__ == "__main__":
    main()

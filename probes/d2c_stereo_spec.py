"""D2c: rebuild a DROID SimFoundry scene on metric stereo depth, in the robot base frame.

Inputs: the SimFoundry scene spec (r1_build_mjcf.py), stereo depth of frame 0 (d2a, checked against the robot by d2b),
SAM 3 masks of each object and the table on the left frame, KarlP cam2base.

1. Each object's stereo points: mask pixels (eroded 2 px) back-projected with the left intrinsics -> camera frame.
2. Each SimFoundry mesh keeps its shape and orientation but gets its OWN scale and position: start from SimFoundry's
   pose mapped into the camera frame; initial scale = median stereo depth / median SimFoundry depth of the object
   (about the camera centre, so its pixel position is kept); then ICP over (scale, translation) between the stereo
   points and the camera-facing half of the mesh surface (nearest neighbours, 30 iterations, trimmed 80%).
3. Table: RANSAC plane on stereo points inside the table mask, largest connected patch -> one static box (top at the
   plane). Gravity = -z of the robot base frame; the table's tilt from it is reported.
4. Objects are re-levelled: the rotation that takes SimFoundry's "up" (mapped to the base frame) onto the measured
   table normal is applied about each object's centre (SimFoundry's ground plane came from monocular depth).
Writes a scene_spec.json in the robot base frame (cam2world = cam2base, so the replay attaches the robot at identity),
plus stereo_fit.json with per-object scale, residuals and start gaps.
Mesh/point work only (trimesh); MuJoCo runs in d1_droid_replay.py (robosuite #798).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R

sys.path.insert(0, str(Path(__file__).parent))
from d0_droid_calib_check import cam2base_matrix  # noqa: E402
from r3_env_fit import box_xml, largest_component_2d, min_area_rect, ransac_plane  # noqa: E402


def quat_to_R(q):
    w, x, y, z = q
    return R.from_quat([x, y, z, w]).as_matrix()


def R_to_quat(Rm):
    x, y, z, w = R.from_matrix(Rm).as_quat()
    return [w, x, y, z]


def backproject(depth, mask, K):
    fx, cx, fy, cy = K
    v, u = np.nonzero(mask & (depth > 0))
    z = depth[v, u]
    return np.c_[(u - cx) * z / fx, (v - cy) * z / fy, z]


def rot_between(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


def icp_scale_translation(P, M, iters=30, trim=0.8, fix_scale=False):
    """find s, t minimising |P - (s*M + t)| over nearest neighbours (M already in camera frame); returns s, t, rms.
    fix_scale (F1, --snap-scale depth): s stays 1, only t is fitted."""
    s, t = 1.0, np.zeros(3)
    for _ in range(iters):
        Mt = s * M + t
        tree = cKDTree(Mt)
        dist, idx = tree.query(P)
        keep = dist <= np.quantile(dist, trim)
        p, m = P[keep], M[idx[keep]]
        pc, mc = p.mean(0), m.mean(0)
        if not fix_scale:
            s = float(np.sum((p - pc) * (m - mc)) / np.sum((m - mc) ** 2))
        t = pc - s * mc
    dist, _ = cKDTree(s * M + t).query(P)
    return s, t, float(np.sqrt(np.mean(np.minimum(dist, np.quantile(dist, trim)) ** 2)))


def projected_width(mesh, v_cam, K_full, shape):
    """5th-95th percentile pixel-column width of the mesh silhouette (same measure as probes/f_m1_width.py)."""
    import cv2
    fx, cx, fy, cy = K_full
    P = np.stack([fx * v_cam[:, 0] / v_cam[:, 2] + cx, fy * v_cam[:, 1] / v_cam[:, 2] + cy], 1)
    sil = np.zeros(shape, np.uint8)
    for t in mesh.faces:
        cv2.fillConvexPoly(sil, np.round(P[t]).astype(np.int32), 1)
    return mask_width(sil)


def mask_width(m):
    return float(np.ptp(np.percentile(np.nonzero(m)[1], [5, 95])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path, help="SimFoundry scene_spec.json (r1_build_mjcf.py)")
    ap.add_argument("--stereo", required=True, type=Path, help="d2a dir with depth_000.npy, stereo.json, masks.npz")
    ap.add_argument("--episode-dir", required=True, type=Path)
    ap.add_argument("--karlp", required=True, type=Path)
    ap.add_argument("--cam2base-json", type=Path, default=None,
                    help="F9: refined cam2base (4x4 under key c2b_new) replacing KarlP's; default KarlP")
    ap.add_argument("--objects", required=True, help='JSON body -> mask name, e.g. {"o1":"tape","o0":"plate"}')
    ap.add_argument("--thick", type=float, default=0.04)
    ap.add_argument("--depth-scale", type=float, default=1.0,
                    help="multiply the stereo depth by this before any fit (A2: robot-referenced correction)")
    ap.add_argument("--drop-unmasked", action="store_true", help="A5: remove objects not in --objects (listed in "
                    "stereo_fit.json) instead of stopping; bodies are renumbered o0, o1, ... in --objects order of index")
    ap.add_argument("--snap-scale", choices=["free", "depth"], default="free",
                    help="free: ICP also fits scale (A5); depth: scale = stereo/mono depth ratio only, ICP fits translation (F1)")
    ap.add_argument("--assembly", choices=["level", "plane", "plane_rest", "plane_rest_refit"], default="level",
                    help="level: level table box at the median table height, objects only lifted (A5); plane: F4-F6 "
                         "(table box in the measured plane, objects rest on it, height along the normal from stereo); plane_rest: "
                         "also F7 (each object turned onto its nearest large convex-hull face); plane_rest_refit: also F8 (translation "
                         "ICP redone after F7)")
    ap.add_argument("--fit-width", action="store_true", help="F13 (needs plane_rest_refit): scale the two local axes across the "
                    "table normal so the projected mesh is as wide as its frame-0 mask, then redo F8, F6, F5")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    st = json.loads((args.stereo / "stereo.json").read_text())
    meta = json.loads(next(args.episode_dir.glob("metadata_*.json")).read_text())
    if args.fit_width and args.assembly != "plane_rest_refit":
        raise SystemExit("--fit-width needs --assembly plane_rest_refit")
    c2b = cam2base_matrix(np.asarray(json.loads((args.karlp / "cam2base_extrinsics.json").read_text())[meta["uuid"]][st["serial"]]))
    if args.cam2base_json is not None:  # F9 (Dec 10)
        c2b = np.asarray(json.loads(args.cam2base_json.read_text())["c2b_new"], dtype=float)
    depth = np.load(args.stereo / "depth_000.npy") * args.depth_scale
    sc = st["scale"]
    fx, cx, fy, cy = st["K_full"]
    K = [fx * sc, cx * sc, fy * sc, cy * sc]
    masks = np.load(args.stereo / "masks.npz")
    Hd, Wd = depth.shape

    def mask_at_depth_res(name):
        m = masks[name]
        ys = (np.arange(Hd) / sc).astype(int).clip(0, m.shape[0] - 1)
        xs = (np.arange(Wd) / sc).astype(int).clip(0, m.shape[1] - 1)
        return m[np.ix_(ys, xs)]

    w2c_sf = np.linalg.inv(np.asarray(spec["cam2world"]))
    fit = {"stereo": str(args.stereo), "baseline_m": st["baseline_m"], "depth_scale": args.depth_scale,
           "snap_scale": args.snap_scale, "assembly": args.assembly, "objects": {}}

    # 3) table in the base frame
    Pt_c = backproject(depth, binary_erosion(mask_at_depth_res("table"), iterations=2), K)
    Pt = Pt_c @ c2b[:3, :3].T + c2b[:3, 3]
    n, d, inl, rms = ransac_plane(Pt, 800, 0.01, lambda n: abs(n[2]) > 0.9)
    if n[2] < 0:
        n, d = -n, -d
    tidx = np.flatnonzero(inl)
    keep = largest_component_2d(Pt[tidx, :2], 0.02)[0]
    tidx = tidx[keep]
    ctr, half, ang = min_area_rect(Pt[tidx, :2])
    top = float(np.median(Pt[tidx, 2]))
    Rz = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
    if args.assembly.startswith("plane"):  # F4: the box's top face lies in the measured plane n.p + d = 0
        top = float(-(n[0] * ctr[0] + n[1] * ctr[1] + d) / n[2])  # plane height above the patch centre
        p_top = np.array([ctr[0], ctr[1], top])
        supports = [{"name": "table", "xml": box_xml("table", p_top - n * args.thick / 2, rot_between(np.array([0, 0, 1.0]), n) @ Rz,
                                                     [half[0], half[1], args.thick / 2], "0.45 0.5 0.5 1")}]
    else:
        supports = [{"name": "table", "xml": box_xml("table", [ctr[0], ctr[1], top - args.thick / 2], Rz,
                                                     [half[0], half[1], args.thick / 2], "0.45 0.5 0.5 1")}]
    fit["table"] = {"n_inliers": int(len(tidx)), "top_z_base_m": round(top, 4), "rms_m": round(rms, 4),
                    "tilt_from_base_z_deg": round(float(np.degrees(np.arccos(abs(n[2])))), 2),
                    "size_m": np.round(2 * half, 3).tolist(), "center_xy_base_m": np.round(ctr, 3).tolist()}
    up_sf_in_base = c2b[:3, :3] @ w2c_sf[:3, :3] @ np.array([0, 0, 1.0])
    level = rot_between(up_sf_in_base, n)
    fit["simfoundry_up_vs_table_normal_deg"] = round(float(np.degrees(np.arccos(np.clip(up_sf_in_base @ n, -1, 1)))), 2)

    out = json.loads(json.dumps(spec))
    out["cam2world"] = c2b.tolist()
    out["supports"] = supports
    out["support"] = {"type": "table_box", "z": top, "source": "stereo depth (FoundationStereo) table plane, base frame"}
    objmap = json.loads(args.objects)
    if args.drop_unmasked:  # A5: objects without a mask are removed from the stereo scene and listed (not silently)
        fit["removed_no_mask"] = [{"body": f"o{i}", "label": o["label"]} for i, o in enumerate(out["objects"])
                                  if f"o{i}" not in objmap]
        keep_b = [f"o{i}" for i in range(len(out["objects"])) if f"o{i}" in objmap]
        out["objects"] = [o for i, o in enumerate(out["objects"]) if f"o{i}" in objmap]
        objmap = {f"o{j}": objmap[b] for j, b in enumerate(keep_b)}
        fit["body_renumbering"] = {b: f"o{j}" for j, b in enumerate(keep_b)}
    for i, o in enumerate(out["objects"]):
        body = f"o{i}"
        if body not in objmap:
            raise SystemExit(f"{body} ({o['label']}) has no mask; every object must be aligned")
        P = backproject(depth, binary_erosion(mask_at_depth_res(objmap[body]), iterations=2), K)
        # SimFoundry mesh surface in the camera frame at SimFoundry's pose
        mesh = trimesh.load(o["visual"], force="mesh")
        pts, fidx = trimesh.sample.sample_surface(mesh, 20000, seed=0)
        nrm = mesh.face_normals[fidx]
        Rw, tw = quat_to_R(o["init_quat_wxyz"]), np.asarray(o["init_pos"])
        Mc = (pts @ Rw.T + tw) @ w2c_sf[:3, :3].T + w2c_sf[:3, 3]
        Nc = nrm @ Rw.T @ w2c_sf[:3, :3].T
        facing = np.einsum("ij,ij->i", Nc, Mc) < 0  # normal points toward the camera
        M = Mc[facing]
        s0 = float(np.median(P[:, 2]) / np.median(M[:, 2]))
        s, t, rms_o = icp_scale_translation(P, s0 * M, fix_scale=args.snap_scale == "depth")
        s_total = s * s0
        # object centre in the camera frame after the fit: same similarity applied to SimFoundry's origin
        c_cam = s * (s0 * (w2c_sf[:3, :3] @ tw + w2c_sf[:3, 3])) + t
        c_base = c2b[:3, :3] @ c_cam + c2b[:3, 3]
        R_base = level @ c2b[:3, :3] @ w2c_sf[:3, :3] @ Rw
        o["init_pos"] = c_base.tolist()
        o["init_quat_wxyz"] = R_to_quat(R_base)
        o["inertial_pos"] = (s_total * np.asarray(o["inertial_pos"])).tolist()
        o["mass"] = o["mass"] * s_total ** 3
        o["diaginertia"] = (np.asarray(o["diaginertia"]) * s_total ** 5).tolist()
        o["visual_scale"] = s_total
        for h in o["hulls"]:
            h["scale"] = (np.asarray(h["scale"]) * s_total).tolist()
        f6, w = {}, np.ones(3)  # w: F13 per-axis width factor
        if args.assembly.startswith("plane_rest"):
            # F7: turn the object about its centre onto the convex-hull face (area >= 10 % of the largest) nearest down
            hull = (mesh.copy().apply_scale(s_total)).convex_hull
            areas = np.array([hull.area_faces[fc].sum() for fc in hull.facets])
            big = np.flatnonzero(areas >= 0.1 * areas.max())
            Nb = hull.facets_normal[big] @ R_base.T
            k7 = int(big[np.argmax(Nb @ -n)]); nk = hull.facets_normal[k7] @ R_base.T
            Rfix = rot_between(nk, -n)
            cen = (mesh.centroid * s_total) @ R_base.T + c_base
            c_base = cen + Rfix @ (c_base - cen)
            R_base = Rfix @ R_base
            o["init_pos"] = c_base.tolist(); o["init_quat_wxyz"] = R_to_quat(R_base)
            f6["f7_rotation_deg"] = round(float(np.degrees(np.arccos(np.clip(nk @ -n, -1, 1)))), 1)
            f6["f7_face_area_share"] = round(float(areas[k7] / areas.max()), 3)
            if args.assembly == "plane_rest_refit":  # F8: translation-only ICP again with the turned mesh
                b2c = np.linalg.inv(c2b)
                Mb = (pts * s_total) @ R_base.T + c_base
                Mc2 = Mb @ b2c[:3, :3].T + b2c[:3, 3]
                Nc2 = (nrm @ R_base.T) @ b2c[:3, :3].T
                fac2 = np.einsum("ij,ij->i", Nc2, Mc2) < 0
                _, t8, rms8 = icp_scale_translation(P, Mc2[fac2], fix_scale=True)
                c_base = c_base + c2b[:3, :3] @ t8
                o["init_pos"] = c_base.tolist()
                f6["f8_shift_cm"] = round(100 * float(np.linalg.norm(t8)), 2)
                f6["f8_shift_along_ray_cm"] = round(100 * float(t8 @ (Mc2[fac2].mean(0) / np.linalg.norm(Mc2[fac2].mean(0)))), 2)
                f6["f8_icp_rms_m"] = round(rms8, 4)
            if args.fit_width:  # F13
                b2c = np.linalg.inv(c2b)
                cosv = np.abs(R_base.T @ n); j = int(np.argmax(cosv)); ang_j = float(np.degrees(np.arccos(min(1.0, cosv[j]))))
                cam = lambda X: (X @ R_base.T + c_base) @ b2c[:3, :3].T + b2c[:3, 3]
                m_full = masks[objmap[body]]
                ratio = mask_width(m_full) / projected_width(mesh, cam(mesh.vertices * s_total), st["K_full"], m_full.shape)
                f6["f13_width_ratio"] = round(ratio, 4); f6["f13_applied"] = bool(ang_j <= 15)
                if ang_j <= 15:  # otherwise "across the normal" has no matching mesh axes: skipped and recorded
                    w = np.full(3, float(np.clip(ratio, 0.6, 1.6))); w[j] = 1.0
                    c_base = c_base + (mesh.centroid * s_total * (1 - w)) @ R_base.T  # keep the centre while widening
                    Mc3 = cam(pts * s_total * w); Nc3 = (nrm / w) @ R_base.T @ b2c[:3, :3].T
                    _, t13, rms13 = icp_scale_translation(P, Mc3[np.einsum("ij,ij->i", Nc3, Mc3) < 0], fix_scale=True)
                    c_base = c_base + c2b[:3, :3] @ t13
                    o["init_pos"] = c_base.tolist()
                    f6["f13_shift_cm"] = round(100 * float(np.linalg.norm(t13)), 2); f6["f13_icp_rms_m"] = round(rms13, 4)
                    o["visual_scale"] = (s_total * w).tolist()
                    for h in o["hulls"]:
                        h["scale"] = (np.asarray(h["scale"]) * w).tolist()
                    o["inertial_pos"] = (np.asarray(o["inertial_pos"]) * w).tolist()
                    o["mass"] = o["mass"] * float(np.prod(w))
                    o["diaginertia"] = (np.asarray(o["diaginertia"]) * float(np.prod(w)) * w.max() ** 2).tolist()  # approximate
        if args.assembly.startswith("plane"):
            # F6: height along the plane normal from stereo (95th percentile of the object's points above the plane),
            # by scaling the mesh along its local axis closest to the normal (if within 15 deg)
            hp = lambda X: (X - p_top) @ n
            h_sim = float(np.ptp(hp((mesh.vertices * s_total * w) @ R_base.T + c_base)))
            h_st = float(np.quantile(hp(P @ c2b[:3, :3].T + c2b[:3, 3]), 0.95))
            cosv = np.abs(R_base.T @ n); j = int(np.argmax(cosv)); ang_j = float(np.degrees(np.arccos(min(1.0, cosv[j]))))
            fh = h_st / h_sim if ang_j <= 15 and h_sim > 0 else 1.0
            e = np.ones(3); e[j] = fh
            o["visual_scale"] = (s_total * w * e).tolist()
            for h in o["hulls"]:
                h["scale"] = (np.asarray(h["scale"]) * e).tolist()
            o["inertial_pos"] = (np.asarray(o["inertial_pos"]) * e).tolist()
            o["mass"] = o["mass"] * fh
            o["diaginertia"] = (np.asarray(o["diaginertia"]) * fh).tolist()  # approximate (rule F6)
            f6 = {**f6, "f6_height_sim_m": round(h_sim, 4), "f6_height_stereo_m": round(h_st, 4), "f6_axis": j,
                  "f6_axis_to_normal_deg": round(ang_j, 1), "f6_height_factor": round(fh, 4)}
            # F5: rest on the plane: move along the normal so the lowest point lies on it (down as well as up)
            v = (mesh.vertices * s_total * w * e) @ R_base.T + c_base
            gap = float(hp(v).min())
            lift = -gap
            c_base = c_base - n * gap
            o["init_pos"] = c_base.tolist()
            v = v - n * gap
        else:
            # start gap to the table: lowest visual vertex vs table top. An object that starts below the table top is lifted
            # onto it (stereo sees its top surface; a bottom below the table is mesh-shape error), and the lift is recorded.
            v = (mesh.vertices * s_total) @ R_base.T + c_base
            gap = float(v[:, 2].min() - top)
            lift = max(0.0, -gap)
            c_base = c_base + np.array([0, 0, lift])
            o["init_pos"] = c_base.tolist()
            v = v + np.array([0, 0, lift])
        fit["objects"][body] = {
            "label": o["label"], "mask": objmap[body], "n_stereo_pts": int(len(P)), "n_mesh_pts_facing": int(len(M)),
            "scale_total": round(s_total, 4), "scale_init_depth_ratio": round(s0, 4), "scale_icp": round(s, 4),
            "icp_translation_cam_m": np.round(t, 4).tolist(), "icp_rms_m": round(rms_o, 4),
            "stereo_centroid_cam_m": np.round(P.mean(0), 4).tolist(),
            "simfoundry_centre_cam_m": np.round(w2c_sf[:3, :3] @ tw + w2c_sf[:3, 3], 4).tolist(),
            "aligned_centre_cam_m": np.round(c_cam, 4).tolist(),
            "size_sorted_m": np.round(np.sort(np.ptp(v, axis=0))[::-1], 4).tolist(),
            "lowest_point_above_table_before_lift_m": round(gap, 4), "lift_applied_m": round(lift, 4),
            "lowest_point_above_table_m": round(float(v[:, 2].min() - top), 4) if args.assembly == "level"
            else round(float(((v - p_top) @ n).min()), 4), **f6}
    (args.out / "scene_spec.json").write_text(json.dumps(out, indent=1))
    (args.out / "stereo_fit.json").write_text(json.dumps(fit, indent=1))
    print(json.dumps(fit, indent=1))


if __name__ == "__main__":
    main()

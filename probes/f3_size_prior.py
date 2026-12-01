"""Fix 3 (Dec 4): correct monocular depth per object from a known size for its category.

Rule (fixed before any result was seen):
  known  = median over the category's RoboCasa instances of the longest side (robocasa_sizes.json, written by
           probes/r1_robocasa_sizes.py; no other size source). The other two sorted dimensions are recorded, not used.
  recon  = longest side of the object's visual-mesh oriented box (spec "obb_extents" x visual_scale).
  s      = known / recon. The object is scaled about the camera centre C: p -> C + s (p - C), mesh/hulls x s,
           mass x s^3, inertia x s^5. Under monocular depth, size and distance scale together, so its pixels stay put.
  Objects whose category is null or not in the file keep s = 1 and are listed.
  Supports (the SimFoundry support plane, and the fitted counter/wall/floor colliders if the spec has them) come from
  the same monocular depth and are scaled about C by the median s of the corrected objects (unchanged if none).
  With --lift-onto-plane (plane supports only), an object whose oriented box ends below the moved plane is lifted
  straight up onto it, as d2c_stereo_spec.py does; the lift is recorded. Otherwise the settle / replay sees the overlap.
Writes <out>/scene_spec.json and <out>/size_fit.json. trimesh not needed (OBB extents are in the spec).
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R


def scale_support_xml(xml, C, s):
    """scale a static geom's pos about C and its size by s (boxes); planes keep size."""
    def pos_sub(mm):
        p = np.array([float(x) for x in mm.group(1).split()])
        q = C + s * (p - C)
        return 'pos="' + " ".join(f"{v:.5f}" for v in q) + '"'
    out = re.sub(r'pos="([^"]+)"', pos_sub, xml, count=1)
    if 'type="box"' in out:
        def size_sub(mm):
            return 'size="' + " ".join(f"{float(v) * s:.5f}" for v in mm.group(1).split()) + '"'
        out = re.sub(r'size="([^"]+)"', size_sub, out, count=1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--sizes", required=True, type=Path)
    ap.add_argument("--categories", required=True, help='JSON body -> RoboCasa category or null, e.g. {"o0":"plate","o1":null}')
    ap.add_argument("--lift-onto-plane", action="store_true",
                    help="plane-support scenes only: an object whose lowest visual-box corner ends below the plane is "
                         "lifted onto it (as d2c_stereo_spec.py does); recorded")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    sizes = json.loads(args.sizes.read_text())
    cats = json.loads(args.categories)
    c2w = np.asarray(spec["cam2world"])
    C = c2w[:3, 3]
    w2c = np.linalg.inv(c2w)
    fit = {"rule": "s = RoboCasa category median longest side / reconstructed OBB longest side; scaled about the camera",
           "sizes_file": str(args.sizes), "camera_world_m": C.round(4).tolist(), "objects": {}, "uncorrected": []}
    out = json.loads(json.dumps(spec))
    svals = []
    for i, o in enumerate(out["objects"]):
        body = f"o{i}"
        cat = cats.get(body)
        vs = o.get("visual_scale", 1.0)
        recon = np.sort(np.asarray(o["obb_extents"]) * vs)[::-1]
        rows = sizes.get(cat) if cat else None
        if not isinstance(rows, list):
            fit["uncorrected"].append({"body": body, "label": o["label"], "category": cat,
                                       "reason": "no category" if not cat else sizes.get(cat, {"error": "not in sizes file"}).get("error")})
            continue
        dims = np.array([sorted(r["size_m"], reverse=True) for r in rows if "size_m" in r])
        known = np.median(dims, 0)
        s = float(known[0] / recon[0])
        svals.append(s)
        p = np.asarray(o["init_pos"])
        o["init_pos"] = (C + s * (p - C)).tolist()
        o["inertial_pos"] = (s * np.asarray(o["inertial_pos"])).tolist()
        o["mass"] = o["mass"] * s ** 3
        o["diaginertia"] = (np.asarray(o["diaginertia"]) * s ** 5).tolist()
        o["visual_scale"] = vs * s
        for h in o["hulls"]:
            h["scale"] = (np.asarray(h["scale"]) * s).tolist()
        for bx in o.get("collision_boxes", []):
            bx["pos"] = (s * np.asarray(bx["pos"])).tolist()
            bx["half"] = (s * np.asarray(bx["half"])).tolist()
        c_cam0 = w2c[:3, :3] @ p + w2c[:3, 3]
        fit["objects"][body] = {
            "label": o["label"], "category": cat, "n_instances": int(len(dims)),
            "known_sorted_median_m": known.round(4).tolist(),
            "known_longest_range_m": [round(float(dims[:, 0].min()), 4), round(float(dims[:, 0].max()), 4)],
            "recon_sorted_m": recon.round(4).tolist(),
            "ratios_sorted_dims": (known / recon).round(3).tolist(),
            "s": round(s, 4),
            "centre_cam_before_m": c_cam0.round(4).tolist(), "centre_cam_after_m": (s * c_cam0).round(4).tolist(),
            "depth_before_m": round(float(c_cam0[2]), 4), "depth_after_m": round(float(s * c_cam0[2]), 4)}
    s_sup = float(np.median(svals)) if svals else 1.0
    fit["support_scale"] = round(s_sup, 4)
    if out["support"]["type"] == "plane":
        z0 = out["support"].get("z", 0.0)
        out["support"]["z"] = float(C[2] + s_sup * (z0 - C[2]))
        fit["plane_z_before_after_m"] = [z0, round(out["support"]["z"], 4)]
    out["supports"] = [dict(sp, xml=scale_support_xml(sp["xml"], C, s_sup)) for sp in out.get("supports", [])]
    if args.lift_onto_plane and out["support"]["type"] == "plane":
        zt = out["support"]["z"]
        fit["lifts"] = {}
        for i, o in enumerate(out["objects"]):
            w, x, y, z = o["init_quat_wxyz"]
            Rm = R.from_quat([x, y, z, w]).as_matrix()
            ext = np.asarray(o["obb_extents"]) * o.get("visual_scale", 1.0)
            T0 = np.asarray(spec["objects"][i]["obb_world"])
            # local OBB frame = inv(original body pose) @ obb_world
            w0, x0, y0, z0_ = spec["objects"][i]["init_quat_wxyz"]
            B0 = np.eye(4)
            B0[:3, :3] = R.from_quat([x0, y0, z0_, w0]).as_matrix()
            B0[:3, 3] = spec["objects"][i]["init_pos"]
            L = np.linalg.inv(B0) @ T0
            sc = o.get("visual_scale", 1.0) / spec["objects"][i].get("visual_scale", 1.0)
            corners = np.array([[a, b, c] for a in (-.5, .5) for b in (-.5, .5) for c in (-.5, .5)]) * ext
            loc = corners @ L[:3, :3].T + sc * L[:3, 3]
            wpts = loc @ Rm.T + np.asarray(o["init_pos"])
            gap = float(wpts[:, 2].min() - zt)
            lift = max(0.0, -gap)
            o["init_pos"] = (np.asarray(o["init_pos"]) + [0, 0, lift]).tolist()
            fit["lifts"][f"o{i}"] = {"label": o["label"], "lowest_obb_corner_above_plane_m": round(gap, 4), "lift_m": round(lift, 4)}
    (args.out / "scene_spec.json").write_text(json.dumps(out, indent=1))
    (args.out / "size_fit.json").write_text(json.dumps(fit, indent=1))
    print(json.dumps(fit, indent=1))


if __name__ == "__main__":
    main()

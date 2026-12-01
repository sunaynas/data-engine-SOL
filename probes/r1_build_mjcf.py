"""Task R1 (mesh half): turn SimFoundry's stage-11 sim-ready objects into a MuJoCo scene spec.

Mesh work only (trimesh). The MuJoCo half is probes/r1_settle.py, run in a separate process: importing trimesh
next to an EGL context corrupts frames (robosuite #798).

Reads, per object (s11_sim/scene_objects_info.json):
  s11_sim/objects/<cat>/<model>/urdf/<model>.urdf   inertial, visual OBJ, CoACD hull OBJs with per-hull scale
  s8_pose/info/<iter>.json["y_up"]                  pose in the camera frame, as stage 12 reads it
  s4_frame/image_<idx>_cam2world.npy                camera -> world (world z up, support plane z = 0)
Initial world pose = cam2world @ y_up, exactly as 12_stabilize_physics.py:180-183 (without its +5 cm drop).

Writes <out>/scene_spec.json (everything r1_settle.py needs, no mesh library required there) and
<out>/mesh_check.json (hull counts, degenerate hulls, scaled-hull union box vs visual mesh box).
"""
import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation as R


def parse_urdf(urdf):
    link = ET.parse(urdf).getroot().find("link")
    inert = link.find("inertial")
    o = inert.find("origin")
    I = inert.find("inertia")
    vis = link.find("visual/geometry/mesh")
    hulls = []
    for c in link.findall("collision"):
        m = c.find("geometry/mesh")
        org = c.find("origin")
        assert [float(x) for x in org.get("xyz").split()] == [0, 0, 0] and [float(x) for x in org.get("rpy").split()] == [0, 0, 0]
        hulls.append({"file": str((urdf.parent / m.get("filename")).resolve()),
                      "scale": [float(x) for x in m.get("scale").split()]})
    assert [float(x) for x in vis.get("scale").split()] == [1, 1, 1]
    return {
        "mass": float(inert.find("mass").get("value")),
        "inertial_pos": [float(x) for x in o.get("xyz").split()],
        # URDF rpy is fixed-axis XYZ (roll about x, then pitch about y, then yaw about z)
        "inertial_quat_wxyz": np.roll(R.from_euler("xyz", [float(x) for x in o.get("rpy").split()]).as_quat(), 1).tolist(),
        "diaginertia": [float(I.get(k)) for k in ("ixx", "iyy", "izz")],
        "visual": str((urdf.parent / vis.get("filename")).resolve()),
        "hulls": hulls,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene-dir", required=True, type=Path)
    ap.add_argument("--img-idx", type=int, help="default: s5_scene/decomposition_frame.json (the frame SimFoundry used)")
    ap.add_argument("--labels", help="JSON iter name -> label. Default (general pipeline): SimFoundry's own category")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sd = args.scene_dir
    if args.img_idx is None:
        args.img_idx = json.loads((sd / "s5_scene/decomposition_frame.json").read_text())["img_idx"]
    cam2world = np.load(sd / f"s4_frame/image_{args.img_idx}_cam2world.npy")
    info = json.loads((sd / "s11_sim/scene_objects_info.json").read_text())
    labels = json.loads(args.labels) if args.labels else {oi["name"]: oi["category"].replace("_", " ") for oi in info.values()}

    objects, checks = [], []
    for idx, oi in sorted(info.items(), key=lambda kv: int(kv[0])):
        urdf = sd / f"s11_sim/objects/{oi['category']}/{oi['model']}/urdf/{oi['model']}.urdf"
        u = parse_urdf(urdf)
        pose = json.loads((sd / f"s8_pose/info/{oi['name']}.json").read_text())["y_up"]
        assert pose["scale"] == [1.0, 1.0, 1.0], pose["scale"]
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = np.asarray(pose["rot"]), np.asarray(pose["trans"])
        T = cam2world @ T

        vis = trimesh.load(u["visual"], force="mesh", process=False)
        hull_pts, degenerate = [], []
        for h in u["hulls"]:
            hm = trimesh.load(h["file"], force="mesh", process=False)
            v = hm.vertices * np.asarray(h["scale"])
            # MuJoCo rejects a mesh whose vertices span < 3 dimensions; record, never drop silently
            if len(v) < 4 or np.linalg.matrix_rank(v - v.mean(0), tol=1e-6) < 3:
                degenerate.append(Path(h["file"]).name)
            hull_pts.append(v)
        hp = np.concatenate(hull_pts)
        world_hull = hp @ T[:3, :3].T + T[:3, 3]
        world_vis = vis.vertices @ T[:3, :3].T + T[:3, 3]
        checks.append({
            "iter": oi["name"], "label": labels[oi["name"]], "simfoundry_category": oi["category"],
            "n_hulls": len(u["hulls"]), "degenerate_hulls": degenerate,
            "visual_faces": len(vis.faces),
            "visual_box_local_m": np.ptp(vis.vertices, 0).round(4).tolist(),
            "hull_union_box_local_m": np.ptp(hp, 0).round(4).tolist(),
            "visual_extents_sorted_m": sorted(np.ptp(vis.vertices, 0).round(4).tolist(), reverse=True),
            "visual_obb_extents_sorted_m": sorted(vis.bounding_box_oriented.primitive.extents.round(4).tolist(), reverse=True),
            "world_min_z_hulls_m": round(float(world_hull[:, 2].min()), 4),
            "world_min_z_visual_m": round(float(world_vis[:, 2].min()), 4),
            "world_hull_aabb_m": [world_hull.min(0).round(4).tolist(), world_hull.max(0).round(4).tolist()],
        })
        obb = vis.bounding_box_oriented.primitive
        obb_world = T @ np.asarray(obb.transform)  # columns = OBB axes in world, translation = OBB center
        kd = sorted(urdf.parent.glob("material/*_Kd.png"))
        objects.append({
            "iter": oi["name"], "label": labels[oi["name"]], "category": oi["category"], "model": oi["model"],
            "friction": oi["friction"], **u,
            "texture": str(kd[0].resolve()) if kd else None,
            "init_pos": T[:3, 3].tolist(),
            "init_quat_wxyz": np.roll(R.from_matrix(T[:3, :3]).as_quat(), 1).tolist(),
            "obb_world": obb_world.tolist(), "obb_extents": np.asarray(obb.extents).tolist(),
        })
        print(checks[-1])

    spec = {"scene_dir": str(sd), "img_idx": args.img_idx, "cam2world": cam2world.tolist(),
            "support": {"type": "plane", "z": 0.0, "source": "SimFoundry stage 3/4 world frame (counter plane at z=0)"},
            "objects": objects}
    K = np.load(sd / "s2_da/da/exports/npz/results.npz")["intrinsics"][args.img_idx]
    spec["K_448x252"] = K.tolist()
    (args.out / "scene_spec.json").write_text(json.dumps(spec, indent=1))
    (args.out / "mesh_check.json").write_text(json.dumps(checks, indent=1))


if __name__ == "__main__":
    main()

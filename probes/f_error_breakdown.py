"""Where the remaining stereo grasp error comes from (recon-fixes.md, rule fixed Dec 9 before computing).

Per replay dir (plain, intact scene): settle / pushed / static split of (object COM - grip site) at the grasp step,
the static part split along the camera ray / sideways / vertical, grip site to the object's mesh surface, stereo
centroid vs fitted centre, and the recorded-EE-to-grip-site offset spread (yardstick check). Base frame = world
(stereo scenes: T_world_base = identity, asserted). CPU only.
"""
import argparse
import json
from pathlib import Path

import h5py
import numpy as np
import trimesh
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as Rot

from a2_decompose import split


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replays", nargs="+", type=Path, required=True)
    ap.add_argument("--episode-root", type=Path, default=Path.home() / "vla-recon/droid")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rows = []
    for d in a.replays:
        r = json.loads((d / "replay.json").read_text()); z = np.load(d / "traj.npz")
        assert np.allclose(r["T_world_base"], np.eye(4)), d
        spec = json.loads(Path(r["scene_spec"]).read_text()); fit = json.loads((Path(r["scene_spec"]).parent / "stereo_fit.json").read_text())
        o = spec["objects"][int(r["object"][1:])]
        q = o["init_quat_wxyz"]; Rm = Rot.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
        com_spec = np.asarray(o["init_pos"]) + Rm @ np.asarray(o["inertial_pos"])
        k = r["grasp_step"]; site = z["grip_site"][k]; obj0, objk = z["obj"][0], z["obj"][k]
        settle, push, static = obj0 - com_spec, objk - obj0, com_spec - site
        c2b = np.asarray(spec["cam2world"]); b2c = np.linalg.inv(c2b)
        to_cam = lambda p: b2c[:3, :3] @ p + b2c[:3, 3]
        st = split(to_cam(com_spec), to_cam(site))  # + along = object farther from the camera than the grip site
        mesh = trimesh.load(o["visual"], force="mesh"); mesh.apply_scale(o.get("visual_scale", 1.0))
        T = np.eye(4); T[:3, :3] = Rm; T[:3, 3] = np.asarray(o["init_pos"]) + settle + push; mesh.apply_transform(T)
        sp, _ = trimesh.sample.sample_surface(mesh, 50000, seed=0)  # dense sample (no rtree here); ~1 mm spacing
        surf = float(cKDTree(sp).query(site)[0])
        ob = mesh.bounding_box_oriented; Tl = np.linalg.inv(ob.primitive.transform)
        inside_box = bool(np.all(np.abs(Tl[:3, :3] @ site + Tl[:3, 3]) <= ob.primitive.extents / 2))
        fo = [v for v in fit["objects"].values() if v["mask"] == "object"][0]
        ray = np.asarray(fo["aligned_centre_cam_m"]); u = ray / np.linalg.norm(ray)
        behind = float((ray - np.asarray(fo["stereo_centroid_cam_m"])) @ u)
        f = h5py.File(a.episode_root / d.parts[2].split("a5_", 1)[1] / "trajectory.h5", "r")
        ee = f["observation/robot_state/cartesian_position"][:, :3]; n = min(len(ee), len(z["grip_site"])); off = np.linalg.norm(z["grip_site"][:n] - ee[:n], axis=1)
        rows.append({"replay": str(d), "label": o["label"], "total_cm": round(100 * float(np.linalg.norm(objk - site)), 1),
                     "settle_cm": round(100 * float(np.linalg.norm(settle)), 1), "pushed_cm": round(100 * float(np.linalg.norm(push)), 1),
                     "static_cm": st["total_cm"], "static_along_cm": st["along_cm"], "static_sideways_cm": st["sideways_cm"],
                     "static_vertical_cm": st["vertical_cm"], "site_to_mesh_surface_cm": round(100 * surf, 1),
                     "site_inside_obb": inside_box, "obb_extents_cm": np.round(100 * np.sort(mesh.bounding_box_oriented.extents)[::-1], 1).tolist(),
                     "fit_centre_behind_stereo_centroid_cm": round(100 * behind, 1), "n_stereo_pts": fo["n_stereo_pts"],
                     "ee_offset_mean_cm": round(100 * float(off.mean()), 1), "ee_offset_spread_cm": round(100 * float(off.max() - off.min()), 2)})
        print(json.dumps(rows[-1]))
    a.out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

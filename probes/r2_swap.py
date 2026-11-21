"""Task R2: replace the handled object (from the clip's goal script) with an unscaled RoboCasa instance.

The RoboCasa object is built exactly as RoboCasa spawns it (MJCFObject + its category's mjcf kwargs: scale,
density, friction, solref/solimp), then attached into the R1 scene with MjSpec.attach, so its collision and
inertia are RoboCasa's own. Pose: the RoboCasa object's reg_bbox is aligned with the reconstructed object's
oriented bounding box (longest/middle/shortest axes matched, centers coincide). Then the R1 'raw' settle.
Same PHYS as r1_settle.py. MuJoCo only (no trimesh).
"""
import os

os.environ["MUJOCO_GL"] = "egl"  # before robosuite: it picks a GL backend at import
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np
from robosuite.utils.mjcf_utils import string_to_array
from scipy.spatial.transform import Rotation as R

sys.path.insert(0, str(Path(__file__).parent))
import r1_settle as r1
from run_manifest import metric, write_manifest
from robocasa.models.objects.kitchen_object_utils import OBJ_CATEGORIES
from robocasa.models.objects.objects import MJCFObject


def align(obb_world, obb_ext, rc_size, rc_center):
    A = np.asarray(obb_world)[:3, :3]
    ia, ir = np.argsort(-np.asarray(obb_ext)), np.argsort(-np.asarray(rc_size))
    Rm = np.zeros((3, 3))
    for k in range(3):
        Rm[:, ir[k]] = A[:, ia[k]]
    if np.linalg.det(Rm) < 0:
        Rm[:, ir[2]] *= -1
    pos = np.asarray(obb_world)[:3, 3] - Rm @ rc_center
    return Rm, pos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, type=Path, help="R1 run dir with scene_spec.json")
    ap.add_argument("--iter", required=True, help="reconstructed object to replace")
    ap.add_argument("--category", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads((args.run / "scene_spec.json").read_text())
    tgt = next(o for o in spec["objects"] if o["iter"] == args.iter)
    rest = {**spec, "objects": [o for o in spec["objects"] if o["iter"] != args.iter]}

    reg, oc, path = next((reg, oc, p) for reg, oc in OBJ_CATEGORIES[args.category].items() for p in oc.mjcf_paths
                         if Path(p).parent.name == args.model)
    kw = oc.get_mjcf_kwargs()
    rc = MJCFObject(name="rc", mjcf_path=path, **kw)
    rc_size = np.asarray(rc.size)
    rc_center = string_to_array(rc._regions["bbox"]["elem"].get("pos"))
    child_xml = (f'<mujoco model="rc"><compiler angle="radian"/>{ET.tostring(rc.asset, encoding="unicode")}'
                 f'<worldbody>{ET.tostring(rc.get_obj(), encoding="unicode")}</worldbody></mujoco>')
    (args.out / "robocasa_object.xml").write_text(child_xml)

    Rm, pos = align(tgt["obb_world"], tgt["obb_extents"], rc_size, rc_center)
    W, H = 448 * r1.UP, 252 * r1.UP
    parent = mujoco.MjSpec.from_string(r1.build_xml(rest, W, H))
    child = mujoco.MjSpec.from_string(child_xml)
    fr = parent.worldbody.add_frame(pos=pos, quat=np.roll(R.from_matrix(Rm).as_quat(), 1))
    rc_body = fr.attach_body(child.worldbody.first_body(), "rc_", "")
    m = parent.compile()
    d = mujoco.MjData(m)
    (args.out / "model.xml").write_text(parent.to_xml())
    bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, rc_body.name)
    mujoco.mj_forward(m, d)
    pen0 = r1.contacts_by_body(m, d).get(bid, {})
    low0 = r1.lowest_point_z(m, d, bid)
    x0, q0 = d.xpos[bid].copy(), d.xquat[bid].copy()

    rec = r1.Rec(m, d, ["input", "oblique"], W, H)
    rec.grab()
    every = round(1 / r1.FPS / m.opt.timestep)
    for s in range(round(r1.SETTLE_S / m.opt.timestep)):
        mujoco.mj_step(m, d)
        if s % every == 0:
            rec.grab()
    disp = float(np.linalg.norm(d.xpos[bid] - x0))
    res = {
        "replaced_iter": args.iter, "replaced_label": tgt["label"],
        "robocasa": {"registry": reg, "category": args.category, "model": args.model, "path": path, **{k: (list(v) if isinstance(v, tuple) else v) for k, v in kw.items()},
                     "size_m": rc_size.round(4).tolist(), "mass_kg": round(float(m.body_subtreemass[bid]), 4)},
        "reconstructed_obb_extents_m": np.round(tgt["obb_extents"], 4).tolist(),
        "reconstructed_mass_kg_simfoundry": tgt["mass"],
        "size_ratio_sorted_robocasa_over_recon": (np.sort(rc_size)[::-1] / np.sort(tgt["obb_extents"])[::-1]).round(3).tolist(),
        "placed_pos": pos.round(4).tolist(), "placed_tilt_from_upright_deg": None,
        "init_penetration_m": {k: round(v, 4) for k, v in pen0.items()},
        "init_lowest_point_z_m": round(low0, 4),
        "displacement_after_settle_m": round(disp, 4),
        "rotation_after_settle_deg": round(r1.quat_angle_deg(d.xquat[bid], q0), 1),
        "final_lowest_point_z_m": round(r1.lowest_point_z(m, d, bid), 4),
        "stays_put": disp <= r1.MOVED_M, "moved_threshold_m": r1.MOVED_M, "phys": r1.PHYS, "settle_s": r1.SETTLE_S,
    }
    # tilt of the RoboCasa object's shortest axis from world z (0 = lying flat)
    short = Rm[:, int(np.argmin(rc_size))]
    res["placed_tilt_from_upright_deg"] = round(float(np.degrees(np.arccos(abs(short[2])))), 1)
    (args.out / "swap.json").write_text(json.dumps(res, indent=1))
    for c, frs in rec.frames.items():
        imageio.imwrite(args.out / f"{c}_before.png", frs[0])
        imageio.imwrite(args.out / f"{c}_after.png", frs[-1])
        imageio.mimwrite(args.out / f"settle_{c}.mp4", frs, fps=r1.FPS, quality=7, macro_block_size=1)
    metric(args.out, "R2.swap", f"{args.iter}->{args.model}", "displacement_after_settle_m", res["displacement_after_settle_m"])
    write_manifest(args.out, sys.executable, {"phys": r1.PHYS})
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

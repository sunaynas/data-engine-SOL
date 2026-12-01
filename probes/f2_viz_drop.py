"""Fix 2 check: render one object's collision geometry, and drop small test boxes into it.

The object (body o<i> from a scene_spec.json) is fixed at its spec pose on its own (no other objects, no environment).
  render  collision geoms only (group 3) and the visual mesh, from above and from an oblique view, same cameras for
          every method.
  drop    a 3x3 grid of 3 cm cubes (30 g), one at a time, released 5 cm above the object's top at xy spread over the
          inner 50% of its footprint; after 1.5 s, the cube's height above the object's lowest point. A cube that
          rests within --base-tol of the bottom reached the base (cavity open there).
MuJoCo only (no trimesh).
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import re
import sys
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from r1_settle import UP, build_xml, lowest_point_z

CUBE = 0.015


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--body", required=True)
    ap.add_argument("--base-tol", type=float, default=0.03)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    i = int(args.body[1:])
    one = dict(spec, objects=[spec["objects"][i]], supports=[], support={"type": "none"})
    xml = build_xml(one, 448 * UP, 252 * UP)
    xml = xml.replace('<freejoint name="j0"/>', "")
    xml = re.sub(r'<camera name="oblique"[^>]*/>', "", xml)
    # world-frame bounds of the collision geoms
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    pts = []
    for g in range(m.ngeom):
        if m.geom_contype[g] == 0:
            continue
        Rg = d.geom_xmat[g].reshape(3, 3)
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[mid]: m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
        else:
            h = m.geom_size[g]
            v = h * np.array([[a, b, c] for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)])
        pts.append(v @ Rg.T + d.geom_xpos[g])
    P = np.concatenate(pts)
    lo, hi = P.min(0), P.max(0)
    ctr = (lo + hi) / 2
    span = hi - lo
    cams = (f'<camera name="top" pos="{ctr[0]} {ctr[1]} {hi[2] + 0.9}" xyaxes="1 0 0 0 1 0" fovy="35"/>'
            f'<camera name="obl" mode="targetbodycom" target="o0" pos="{ctr[0] + 0.45} {ctr[1] - 0.45} {hi[2] + 0.35}" fovy="45"/>')
    cubes = "".join(f'<body name="c{k}" pos="{50 + k} 50 1"><freejoint/><geom type="box" size="{CUBE} {CUBE} {CUBE}" mass="0.03" rgba="1 0.5 0 1"/></body>'
                    for k in range(9))
    xml = xml.replace("</worldbody>", cams + cubes + "</worldbody>")
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    r = mujoco.Renderer(m, 600, 800)
    opt = mujoco.MjvOption()
    views = []
    for cam in ("top", "obl"):
        for groups in ((1,), (3,)):
            opt.geomgroup[:] = 0
            for gidx in groups:
                opt.geomgroup[gidx] = 1
            r.update_scene(d, camera=cam, scene_option=opt)
            views.append(r.render().copy())
    grid = np.concatenate([np.concatenate(views[:2], 1), np.concatenate(views[2:], 1)], 0)
    Image.fromarray(grid).save(args.out / "collision_views.png")  # rows: top, oblique; cols: visual, collision

    low = lowest_point_z(m, d, mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "o0"))
    res = []
    xs = ctr[0] + np.array([-0.25, 0, 0.25]) * span[0]
    ys = ctr[1] + np.array([-0.25, 0, 0.25]) * span[1]
    for k, (x, y) in enumerate([(x, y) for x in xs for y in ys]):
        mujoco.mj_resetData(m, d)
        for kk in range(9):
            a = m.jnt_qposadr[m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"c{kk}")]]
            d.qpos[a: a + 3] = [x, y, hi[2] + 0.05] if kk == k else [50 + kk, 50, 1]
            d.qpos[a + 3: a + 7] = [1, 0, 0, 0]
        for _ in range(int(1.5 / m.opt.timestep)):
            mujoco.mj_step(m, d)
        a = m.jnt_qposadr[m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"c{k}")]]
        z = float(d.qpos[a + 2])
        res.append({"xy": [round(x, 3), round(y, 3)], "cube_bottom_above_lowest_m": round(z - CUBE - low, 4),
                    "fell_through_or_off": bool(z < low - 0.05),
                    "reached_base": bool(low - 0.05 <= z - CUBE <= low + args.base_tol)})
    out = {"spec": str(args.spec), "body": args.body, "label": spec["objects"][i]["label"],
           "object_height_m": round(float(hi[2] - low), 4), "base_tol_m": args.base_tol, "drops": res,
           "n_reached_base": sum(x["reached_base"] for x in res), "n_fell_off": sum(x["fell_through_or_off"] for x in res),
           "n_collision_geoms": int(sum(1 for g in range(m.ngeom) if m.geom_bodyid[g] == 1 and m.geom_contype[g]))}
    (args.out / "drop.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "drops"}), [x["cube_bottom_above_lowest_m"] for x in res])


if __name__ == "__main__":
    main()

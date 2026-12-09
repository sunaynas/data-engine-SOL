"""Task R1 (MuJoCo half): build an MJCF from scene_spec.json, measure initial interpenetration, settle, render.

No trimesh in this process (robosuite #798). Spec written by probes/r1_build_mjcf.py (SimFoundry) or any other
converter that writes the same schema (SceneRig, Real2Gym), so every method gets identical physics settings.

Variants:
  raw  all objects at the reconstructed pose, released together, PHYS settings, SETTLE_S seconds.
  fix_plane  same as fix, but the lift only resolves overlap with static support geoms (counter, walls);
       object-object overlap at the reconstructed pose is left in place.
  fix  the cheap fix: objects added bottom-up (sorted by lowest hull point), each lifted until it has no contact
       deeper than 0 with what is already placed, plus LIFT_MM; each placed object gets a short damped settle
       (DAMP_S at dof damping DAMP) before the next one is added; then everything is released together,
       undamped, for SETTLE_S seconds. Displacement is measured from the reconstructed pose, so the lift counts.

Outputs in <run>/<variant>/: settle.json (per object), traj.npz (qpos at 30 Hz), model.xml,
frames (input camera and an oblique camera) before/after, settle_<cam>.mp4.
"""
import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import imageio.v2 as imageio
import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric, write_manifest

PHYS = dict(timestep=0.002, integrator="implicitfast", cone="pyramidal", gravity="0 0 -9.81")
SETTLE_S = 2.0
LIFT_MM = 3.0
DAMP = 5.0
DAMP_S = 0.3
MOVED_M = 0.02
UP = 3  # render at 3x the 448x252 DA3 intrinsics
FPS = 30


def quat_angle_deg(q0, q1):
    d = abs(float(np.dot(q0, q1)) / (np.linalg.norm(q0) * np.linalg.norm(q1)))
    return float(np.degrees(2 * np.arccos(min(1.0, d))))


def camera_xml(name, cam2world, K, W, H):
    """OpenCV camera (x right, y down, z forward) -> MuJoCo camera (x right, y up, looks along -z)."""
    Rm = cam2world[:3, :3] @ np.diag([1.0, -1.0, -1.0])
    x, y = Rm[:, 0], Rm[:, 1]
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    return (f'<camera name="{name}" pos="{" ".join(map(str, cam2world[:3, 3]))}" '
            f'xyaxes="{" ".join(map(str, x))} {" ".join(map(str, y))}" resolution="{W} {H}" '
            f'sensorsize="{W / 1000} {H / 1000}" focalpixel="{fx} {fy}" principalpixel="{cx - W / 2} {H / 2 - cy}"/>')


def build_xml(spec, W, H, marker=None):
    K = np.asarray(spec["K_448x252"]) * np.array([[UP], [UP], [1]])
    c2w = np.asarray(spec["cam2world"])
    a, b = ["<asset>"], []
    for i, o in enumerate(spec["objects"]):
        if o.get("texture"):
            a.append(f'<texture name="t{i}" type="2d" file="{o["texture"]}"/>')
            a.append(f'<material name="m{i}" texture="t{i}"/>')
        vs = o.get("visual_scale", 1.0)  # set only by a world rescale (probes/d1_droid_replay.py); default unchanged
        vs3 = [float(vs)] * 3 if np.isscalar(vs) else [float(x) for x in vs]  # per-axis since F6 (Dec 9)
        a.append(f'<mesh name="v{i}" file="{o["visual"]}"' + (f' scale="{vs3[0]} {vs3[1]} {vs3[2]}"' if vs3 != [1.0] * 3 else "") + "/>")
        for j, h in enumerate(o["hulls"]):
            a.append(f'<mesh name="h{i}_{j}" file="{h["file"]}" scale="{" ".join(map(str, h["scale"]))}"/>')
        fr = o["friction"]
        geoms = [f'<geom name="o{i}_vis" type="mesh" mesh="v{i}" contype="0" conaffinity="0" group="1" '
                 + (f'material="m{i}"' if o.get("texture") else 'rgba="0.7 0.7 0.7 1"') + '/>']
        geoms += [f'<geom name="o{i}_h{j}" type="mesh" mesh="h{i}_{j}" group="3" rgba="1 0 0 0.3" '
                  f'friction="{fr} 0.005 0.0001"/>' for j in range(len(o["hulls"]))]
        # optional box colliders (probes/f2_collision.py --method boxes), in the object's mesh frame; absent in older specs
        geoms += [f'<geom name="o{i}_b{j}" type="box" pos="{" ".join(map(str, bx["pos"]))}" size="{" ".join(map(str, bx["half"]))}" '
                  + (f'quat="{" ".join(map(str, bx["quat"]))}" ' if "quat" in bx else "")
                  +
                  f'group="3" rgba="0 0 1 0.3" friction="{fr} 0.005 0.0001"/>' for j, bx in enumerate(o.get("collision_boxes", []))]
        iq = " ".join(map(str, o["inertial_quat_wxyz"]))
        b.append(f'<body name="o{i}" pos="{" ".join(map(str, o["init_pos"]))}" quat="{" ".join(map(str, o["init_quat_wxyz"]))}">'
                 f'<freejoint name="j{i}"/><inertial pos="{" ".join(map(str, o["inertial_pos"]))}" quat="{iq}" '
                 f'mass="{o["mass"]}" diaginertia="{" ".join(map(str, o["diaginertia"]))}"/>' + "".join(geoms) + "</body>")
    bg = spec.get("background")  # visual-only background mesh (probes/g_background.py); absent in older specs
    if bg:
        a.append(f'<texture name="tbg" type="2d" file="{bg["texture"]}"/><material name="mbg" texture="tbg"/>'
                 f'<mesh name="bg" file="{bg["obj"]}"/>')
    a.append("</asset>")
    sup = []
    for k, s in enumerate(spec.get("supports", [])):  # static colliders (SceneRig counter/walls)
        # with a background mesh the colliders are physics only: moved to group 3 (hidden in renders)
        sup.append(s["xml"].replace("<geom ", '<geom group="3" ', 1) if bg and 'group="' not in s["xml"] else s["xml"])
    if bg:
        sup.append('<geom name="background" type="mesh" mesh="bg" material="mbg" contype="0" conaffinity="0" group="1"/>')
    support = spec["support"]
    if support["type"] == "plane":
        sup.append(f'<geom name="support" type="plane" pos="0 0 {support["z"]}" size="3 3 0.1" rgba="0.55 0.5 0.45 1" friction="0.8 0.005 0.0001"/>')
    mk = f'<site name="marker" pos="{" ".join(map(str, marker))}" size="0.01" rgba="1 0 1 1"/>' if marker is not None else ""
    center = np.mean([o["init_pos"] for o in spec["objects"]], 0)
    obl_pos = center + np.array([0.45, -0.55, 0.45])
    return f"""<mujoco model="r1">
<compiler angle="radian" autolimits="true"/>
<option timestep="{PHYS['timestep']}" integrator="{PHYS['integrator']}" cone="{PHYS['cone']}" gravity="{PHYS['gravity']}"/>
<visual><global offwidth="{W}" offheight="{H}"/><headlight ambient="0.5 0.5 0.5" diffuse="0.5 0.5 0.5"/></visual>
{''.join(a)}
<worldbody>
<light pos="{center[0]} {center[1]} {center[2] + 2}" dir="0 0 -1" diffuse="0.6 0.6 0.6"/>
{camera_xml('input', c2w, K, W, H)}
<camera name="oblique" mode="targetbody" target="o0" pos="{' '.join(map(str, obl_pos))}" fovy="50"/>
{''.join(sup)}{mk}
{''.join(b)}
</worldbody></mujoco>"""


def contacts_by_body(m, d):
    """max penetration (m, positive = overlap) per body, and with whom."""
    out = {}
    for c in d.contact[: d.ncon]:
        if c.dist >= 0:
            continue
        b1, b2 = m.geom_bodyid[c.geom1], m.geom_bodyid[c.geom2]
        for b, other in ((b1, b2), (b2, b1)):
            if b == 0:
                continue
            nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, other) if other else mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, c.geom1 if b1 == 0 else c.geom2)
            cur = out.setdefault(int(b), {})
            cur[nm] = max(cur.get(nm, 0.0), float(-c.dist))
    return out


def lowest_point_z(m, d, body):
    """lowest world z over the collision geoms of a body (mesh vertices; AABB corners for primitives)."""
    zs = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != body or (m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0):
            continue
        Rg = d.geom_xmat[g].reshape(3, 3)
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[mid]: m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
        else:
            c, h = m.geom_aabb[g][:3], m.geom_aabb[g][3:]
            v = c + h * np.array([[i, j, k] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)])
        zs.append((v @ Rg.T + d.geom_xpos[g])[:, 2].min())
    return float(min(zs))


class Rec:
    def __init__(self, m, d, cams, W, H):
        self.r = mujoco.Renderer(m, H, W)
        self.cams, self.m, self.d = cams, m, d
        self.frames = {c: [] for c in cams}
        self.qpos = []

    def grab(self):
        self.qpos.append(self.d.qpos.copy())
        for c in self.cams:
            self.r.update_scene(self.d, camera=c)
            self.frames[c].append(self.r.render().copy())


def run(spec, variant, out, W, H, record=True):
    out.mkdir(parents=True, exist_ok=True)
    xml = build_xml(spec, W, H)
    (out / "model.xml").write_text(xml)
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    n = len(spec["objects"])
    bid = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"o{i}") for i in range(n)]
    jadr = [m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"j{i}")] for i in range(n)]
    dadr = [m.jnt_dofadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"j{i}")] for i in range(n)]
    mujoco.mj_forward(m, d)
    q_recon = d.qpos.copy()
    pen0 = contacts_by_body(m, d)
    low0 = [lowest_point_z(m, d, b) for b in bid]
    rec = Rec(m, d, ["input", "oblique"], W, H) if record else None
    every = max(1, round(1 / FPS / m.opt.timestep))
    steps_settle = round(SETTLE_S / m.opt.timestep)
    placement = []
    if rec:
        rec.grab()  # frame 0 = every object at its reconstructed pose, for every variant

    if variant in ("fix", "fix_plane"):
        order = sorted(range(n), key=lambda i: low0[i])
        park = lambda i, k: d.qpos.__setitem__(slice(jadr[i], jadr[i] + 3), [50.0 + 5 * k, 50.0, 5.0])
        for k, i in enumerate(order):
            park(i, k)
        mujoco.mj_forward(m, d)
        placed = []
        for i in order:
            d.qpos[jadr[i]: jadr[i] + 7] = q_recon[jadr[i]: jadr[i] + 7]
            d.qvel[:] = 0
            lift = 0.0
            for _ in range(200):
                mujoco.mj_forward(m, d)
                pen = contacts_by_body(m, d).get(bid[i], {})
                if variant == "fix_plane":  # resolve only overlap with static support geoms, keep object-object overlap
                    pen = {k: v for k, v in pen.items() if not (k.startswith("o") and k[1:].isdigit())}
                deep = max(pen.values()) if pen else 0.0
                if deep <= 0:
                    break
                step = deep + 1e-4
                d.qpos[jadr[i] + 2] += step
                lift += step
            d.qpos[jadr[i] + 2] += LIFT_MM / 1000
            lift += LIFT_MM / 1000
            placed.append(i)
            m.dof_damping[:] = 0
            for j in placed:
                m.dof_damping[dadr[j]: dadr[j] + 6] = DAMP
            for s in range(round(DAMP_S / m.opt.timestep)):
                mujoco.mj_step(m, d)
                for k2, j in enumerate(order):  # keep not-yet-placed objects parked
                    if j not in placed:
                        park(j, k2)
                        d.qvel[dadr[j]: dadr[j] + 6] = 0
                if rec and s % every == 0:
                    rec.grab()
            placement.append({"iter": spec["objects"][i]["iter"], "lift_m": round(lift, 4)})
        m.dof_damping[:] = 0
    q_start = d.qpos.copy()
    max_disp = np.zeros(n)
    for s in range(steps_settle):
        mujoco.mj_step(m, d)
        for i in range(n):
            max_disp[i] = max(max_disp[i], np.linalg.norm(d.qpos[jadr[i]: jadr[i] + 3] - q_recon[jadr[i]: jadr[i] + 3]))
        if rec and s % every == 0:
            rec.grab()
    rows = []
    sup_z = spec["support"].get("z", 0.0)
    for i, o in enumerate(spec["objects"]):
        a = jadr[i]
        disp = float(np.linalg.norm(d.qpos[a: a + 3] - q_recon[a: a + 3]))
        low1 = lowest_point_z(m, d, bid[i])
        rows.append({
            "iter": o["iter"], "label": o["label"],
            "init_penetration_m": {k: round(v, 4) for k, v in pen0.get(bid[i], {}).items()},
            "init_max_penetration_m": round(max(pen0.get(bid[i], {"": 0.0}).values()), 4),
            "init_lowest_point_z_m": round(low0[i], 4),
            "final_lowest_point_z_m": round(low1, 4),
            "displacement_after_settle_m": round(disp, 4),
            "max_displacement_during_settle_m": round(float(max_disp[i]), 4),
            "rotation_after_settle_deg": round(quat_angle_deg(d.qpos[a + 3: a + 7], q_recon[a + 3: a + 7]), 1),
            "moved_gt_2cm": disp > MOVED_M,
            "below_support": low1 < sup_z - 0.01,
            "final_speed_mps": round(float(np.linalg.norm(d.qvel[dadr[i]: dadr[i] + 3])), 4),
        })
    res = {"variant": variant, "phys": PHYS, "settle_s": SETTLE_S, "lift_mm": LIFT_MM, "damp": DAMP, "damp_s": DAMP_S,
           "moved_threshold_m": MOVED_M, "placement": placement, "objects": rows,
           "n_moved_gt_2cm": sum(r["moved_gt_2cm"] for r in rows), "n_below_support": sum(r["below_support"] for r in rows),
           "n_objects": n}
    (out / "settle.json").write_text(json.dumps(res, indent=1))
    if rec:
        np.savez_compressed(out / "traj.npz", qpos=np.array(rec.qpos))
        for c, fr in rec.frames.items():
            imageio.imwrite(out / f"{c}_before.png", fr[0])
            imageio.imwrite(out / f"{c}_after.png", fr[-1])
            imageio.mimwrite(out / f"settle_{c}.mp4", fr, fps=FPS, quality=7, macro_block_size=1)
    return res


def camera_selfcheck(spec, out, W, H):
    """Render a marker site at a known world point; compare its pixel centroid with the pinhole projection."""
    c2w = np.asarray(spec["cam2world"])
    K = np.asarray(spec["K_448x252"]) * np.array([[UP], [UP], [1]])
    pts = [np.asarray(spec["objects"][i]["init_pos"]) for i in range(len(spec["objects"]))]
    res = []
    for p in pts:
        m = mujoco.MjModel.from_xml_string(build_xml({**spec, "objects": spec["objects"][:1]}, W, H, marker=p))
        m.geom_rgba[:, 3] = 0  # hide everything except the site
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        r = mujoco.Renderer(m, H, W)
        r.enable_segmentation_rendering()
        r.update_scene(d, camera="input")
        seg = r.render()
        sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, "marker")
        ys, xs = np.nonzero((seg[..., 0] == sid) & (seg[..., 1] == int(mujoco.mjtObj.mjOBJ_SITE)))
        pc = np.linalg.inv(c2w) @ np.append(p, 1)
        uv = (K @ pc[:3])[:2] / pc[2]
        res.append({"world": p.round(4).tolist(), "projected_px": uv.round(1).tolist(),
                    "rendered_px": [round(float(xs.mean()), 1), round(float(ys.mean()), 1)] if len(xs) else None})
        r.close()
    (out / "camera_selfcheck.json").write_text(json.dumps(res, indent=1))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, type=Path)
    ap.add_argument("--variants", nargs="+", default=["raw", "fix"])
    ap.add_argument("--method", default="simfoundry")
    args = ap.parse_args()
    spec = json.loads((args.run / "scene_spec.json").read_text())
    W, H = 448 * UP, 252 * UP
    print(camera_selfcheck(spec, args.run, W, H))
    for v in args.variants:
        res = run(spec, v, args.run / v, W, H)
        for r in res["objects"]:
            print(v, r)
        for key in ("n_moved_gt_2cm", "n_below_support"):
            metric(args.run, f"R1.settle.{v}", args.method, key, f"{res[key]}/{res['n_objects']}")
    write_manifest(args.run, sys.executable, {"phys": PHYS, "settle_s": SETTLE_S})


if __name__ == "__main__":
    main()

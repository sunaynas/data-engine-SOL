"""Dec 4 fixes (MuJoCo half): settle a scene_spec.json and score it, with the Nov 23 physics unchanged.

Reuses probes/r1_settle.py (build_xml, PHYS, SETTLE_S, contact and lowest-point helpers) and probes/r4_iou.py (score),
so every number is comparable with last week's. No trimesh in this process (robosuite #798).

Variants:
  raw   every object at the spec pose, released together for SETTLE_S (= r1_settle raw).
  push  Fix 1B: objects placed bottom-up (lowest hull point); each is moved by the smallest translation that clears
        everything already placed (environment + earlier objects): search shells of radius 0..20 cm in 2 mm steps,
        256 directions each (Fibonacci sphere); the first collision-free translation is taken, plus 1 mm along it.
        No rotation, no damped pre-settle. Then all released together for SETTLE_S.
        --max-push caps the shell radius; --drop then lowers each object onto what is below it. --lift (stack rule):
        an object no push within the cap clears is moved straight up (2 mm steps, up to LIFT_MAX_M) until it clears
        the objects already placed, so it rests on them after --drop instead of starting deep inside them.

Per object: max interpenetration at the spec pose and at the start pose (after any push), push translation,
displacement/rotation after SETTLE_S from the start pose and from the spec pose, moved > 2 cm (from the spec pose,
as last week's fix variant), mask IoU (r4_iou.score) at the start pose and after the settle. Settle wall time.
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import sys
import time
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from r1_settle import FPS, MOVED_M, PHYS, SETTLE_S, UP, Rec, build_xml, contacts_by_body, lowest_point_z, quat_angle_deg
from r4_iou import score
from run_manifest import write_manifest

FRAME = os.path.expanduser("~/vla-recon/repos/SimFoundry/Data/clip_A_task/s1_video/frames_subsampled_15/frame_0047.png")


CLEAR_M = 1e-3  # required clearance for a push-out pose
RADII = np.round(np.arange(0.0, 0.2001, 0.002), 4)


def fibonacci_sphere(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * k / n)
    th = np.pi * (1 + 5 ** 0.5) * k
    return np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]


DIRS = fibonacci_sphere(256)


def deepest_contact(m, d, body, allowed):
    """(depth, unit direction to move `body` out) of its deepest penetrating contact with a body in `allowed` (0 = world)."""
    best = (0.0, None)
    for c in d.contact[: d.ncon]:
        if c.dist >= 0:
            continue
        b1, b2 = m.geom_bodyid[c.geom1], m.geom_bodyid[c.geom2]
        if body not in (b1, b2):
            continue
        other = b2 if b1 == body else b1
        if other not in allowed:
            continue
        n = np.array(c.frame[:3])  # contact normal, from geom1 to geom2
        dirn = n if b2 == body else -n
        if -c.dist > best[0]:
            best = (float(-c.dist), dirn)
    return best


def footprint_area(m, d, body):
    """area of the world-xy bounding box of a body's collision geoms (mesh vertices; box corners)."""
    pts = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != body or (m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0):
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
    return float(np.prod(P[:, :2].max(0) - P[:, :2].min(0)))


DROP_STEP_M, DROP_MAX_M, UNSUPPORTED_M = 0.002, 1.0, 0.01
LIFT_STEP_M, LIFT_MAX_M = 0.002, 0.30  # stack rule: straight-up search when no push within the cap clears


BAD_MESH_RHO = 0.15  # SimuScene's threshold


def z_extent(m, d, body):
    """world-z extent of a body's collision geoms, from each geom's bounding box (exact for boxes)."""
    lo, hi = np.inf, -np.inf
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != body or (m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0):
            continue
        Rg = d.geom_xmat[g].reshape(3, 3)
        pc = d.geom_xpos[g] + Rg @ m.geom_aabb[g, :3]  # geom-frame bounding box (exact for boxes)
        hz = np.abs(Rg[2]) @ m.geom_aabb[g, 3:]
        lo, hi = min(lo, pc[2] - hz), max(hi, pc[2] + hz)
    return float(hi - lo)


def drop_to_contact(m, d, jadr_i, body, others):
    """lower one body straight down in DROP_STEP_M steps until it would penetrate a body in `others` (0 = world);
    it is left one step above that, i.e. resting within DROP_STEP_M. Returns the drop (m)."""
    z0 = d.qpos[jadr_i + 2]
    dz = 0.0
    while dz < DROP_MAX_M:
        d.qpos[jadr_i + 2] = z0 - (dz + DROP_STEP_M)
        mujoco.mj_forward(m, d)
        if deepest_contact(m, d, body, others)[1] is not None:
            break
        dz += DROP_STEP_M
    d.qpos[jadr_i + 2] = z0 - dz
    mujoco.mj_forward(m, d)
    return dz


def run(spec, variant, out, W, H, bodies_iou, ref, record=True, order_by="lowest", max_push=None, drop=False,
        lift=False, search_rollout_s=0.3, search_seed=0):
    out.mkdir(parents=True, exist_ok=True)
    xml = build_xml(spec, W, H)
    # arena size only (thousands of box colliders overflow the default); no effect on the physics
    xml = xml.replace("<compiler ", '<size memory="1G"/><compiler ', 1)
    (out / "model.xml").write_text(xml)
    m = mujoco.MjModel.from_xml_string(xml)
    d = mujoco.MjData(m)
    n = len(spec["objects"])
    bid = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, f"o{i}") for i in range(n)]
    jadr = [m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"j{i}")] for i in range(n)]
    dadr = [m.jnt_dofadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"j{i}")] for i in range(n)]
    mujoco.mj_forward(m, d)
    q_spec = d.qpos.copy()
    pen_spec = contacts_by_body(m, d)
    low0 = [lowest_point_z(m, d, b) for b in bid]
    push = {}
    if variant == "push":
        if order_by == "area":  # supports first: largest xy footprint placed first
            area0 = [footprint_area(m, d, b) for b in bid]
            order = sorted(range(n), key=lambda i: -area0[i])
        else:
            order = sorted(range(n), key=lambda i: low0[i])
        for k, i in enumerate(order):
            d.qpos[jadr[i]: jadr[i] + 3] = [50.0 + 5 * k, 50.0, 5.0]
        placed = {0}
        for i in order:
            p0 = q_spec[jadr[i]: jadr[i] + 3].copy()
            d.qpos[jadr[i]: jadr[i] + 7] = q_spec[jadr[i]: jadr[i] + 7]
            found, n_checked = None, 0
            for r in (RADII if max_push is None else RADII[RADII <= max_push + 1e-9]):
                for u in (DIRS if r > 0 else DIRS[:1]):
                    d.qpos[jadr[i]: jadr[i] + 3] = p0 + r * u
                    mujoco.mj_forward(m, d)
                    n_checked += 1
                    if deepest_contact(m, d, bid[i], placed)[1] is None:
                        found = (r + CLEAR_M) * u if r > 0 else np.zeros(3)
                        break
                if found is not None:
                    break
            lifted = None
            if found is None and lift:
                # stack rule (general): an overlap deeper than the push cap means one reconstructed mesh fills space the
                # other occupies (e.g. a bowl rebuilt nearly solid). Objects placed earlier (larger footprint) are the
                # supports, so this one goes straight up until it clears them; the drop step then rests it on them.
                for dz in np.arange(LIFT_STEP_M, LIFT_MAX_M + 1e-9, LIFT_STEP_M):
                    d.qpos[jadr[i]: jadr[i] + 3] = p0 + [0, 0, dz]
                    mujoco.mj_forward(m, d)
                    n_checked += 1
                    if deepest_contact(m, d, bid[i], placed)[1] is None:
                        lifted = float(dz + CLEAR_M)
                        found = np.array([0, 0, lifted])
                        break
            resolved = found is not None
            if not resolved:  # never drop: left at its spec pose, counted as unresolved
                found = np.zeros(3)
            d.qpos[jadr[i]: jadr[i] + 3] = p0 + found
            mujoco.mj_forward(m, d)
            push[spec["objects"][i]["iter"]] = {"resolved": resolved, "translation_m": np.round(found, 4).tolist(),
                                                "norm_m": round(float(np.linalg.norm(found)), 4), "poses_checked": n_checked,
                                                "residual_depth_m": round(deepest_contact(m, d, bid[i], placed)[0], 5)}
            if lifted is not None:
                push[spec["objects"][i]["iter"]]["lift_m"] = round(lifted, 4)
                push[spec["objects"][i]["iter"]]["flag"] = f"needs a push > {max_push} m (cap); lifted {lifted:.3f} m"
            elif not resolved and max_push is not None:
                push[spec["objects"][i]["iter"]]["flag"] = f"needs a push > {max_push} m (cap); left at its spec pose"
            placed.add(bid[i])
        if drop:  # general rule for objects resting on something not reconstructed: lower onto what is below, flag
            for i in sorted(range(n), key=lambda i: lowest_point_z(m, d, bid[i])):
                dz = drop_to_contact(m, d, jadr[i], bid[i], {0, *[bid[j] for j in range(n) if j != i]})
                e = push[spec["objects"][i]["iter"]]
                e["drop_m"] = round(dz, 4)
                e["unsupported_gt_1cm"] = dz > UNSUPPORTED_M
    if variant == "search":  # sampled 6-DoF pose search, MuJoCo in the loop (probes/g_pose_search.py, report §6f)
        from g_pose_search import search
        t_s = time.perf_counter()
        rep = search(m, d, bid, jadr, sorted(range(n), key=lambda i: low0[i]), rollout_s=search_rollout_s, seed=search_seed)
        push = {spec["objects"][i]["iter"]: {**v, "resolved": True} for i, v in rep.items()}
        search_wall_s = round(time.perf_counter() - t_s, 1)
    elif variant == "sdf":  # Real2Sim stage 1: support graph + SDF penetration/contact + anchor (probes/g_sdf_opt.py)
        from g_sdf_opt import optimise
        t_s = time.perf_counter()
        rep = optimise(m, d, bid, jadr)
        push = {spec["objects"][i]["iter"]: {**v, "resolved": True} for i, v in rep.items()}
        search_wall_s = round(time.perf_counter() - t_s, 1)
    else:
        search_wall_s = None
    mujoco.mj_forward(m, d)
    q_start = d.qpos.copy()
    zext = [z_extent(m, d, b) for b in bid]
    pen_start = contacts_by_body(m, d)
    iou_start = score(m, d, bodies_iou, ref, out / "iou_start_overlay.png", FRAME)
    rec = Rec(m, d, ["input", "oblique"], W, H) if record else None
    if rec:
        rec.grab()
    every = max(1, round(1 / FPS / m.opt.timestep))
    t0 = time.perf_counter()
    sim_time = 0.0
    for s in range(round(SETTLE_S / m.opt.timestep)):
        ts = time.perf_counter()
        mujoco.mj_step(m, d)
        sim_time += time.perf_counter() - ts
        if rec and s % every == 0:
            rec.grab()
    wall = time.perf_counter() - t0
    iou_end = score(m, d, bodies_iou, ref, out / "iou_settled_overlay.png", FRAME)
    rows = []
    for i, o in enumerate(spec["objects"]):
        a = jadr[i]
        disp_spec = float(np.linalg.norm(d.qpos[a: a + 3] - q_spec[a: a + 3]))
        disp_start = float(np.linalg.norm(d.qpos[a: a + 3] - q_start[a: a + 3]))
        rows.append({
            "iter": o["iter"], "label": o["label"],
            "pen_at_spec_pose_m": {k: round(v, 4) for k, v in pen_spec.get(bid[i], {}).items()},
            "max_pen_at_spec_pose_mm": round(1000 * max(pen_spec.get(bid[i], {"": 0.0}).values()), 1),
            "pen_at_start_m": {k: round(v, 4) for k, v in pen_start.get(bid[i], {}).items()},
            "max_pen_at_start_mm": round(1000 * max(pen_start.get(bid[i], {"": 0.0}).values()), 1),
            "push": push.get(o["iter"]),
            "displacement_from_start_m": round(disp_start, 4),
            "displacement_from_spec_m": round(disp_spec, 4),
            "rotation_from_start_deg": round(quat_angle_deg(d.qpos[a + 3: a + 7], q_start[a + 3: a + 7]), 1),
            "moved_gt_2cm_from_start": disp_start > MOVED_M,
            "moved_gt_2cm_from_spec": disp_spec > MOVED_M,
            "final_speed_mps": round(float(np.linalg.norm(d.qvel[dadr[i]: dadr[i] + 3])), 4),
            # SimuScene (arXiv 2606.03994) reconstruction-failure test: gravity-axis displacement over own height
            "height_m": round(zext[i], 4),
            "gravity_disp_over_height": round(abs(d.qpos[a + 2] - q_spec[a + 2]) / max(zext[i], 1e-6), 3),
            "probable_bad_mesh": bool(abs(d.qpos[a + 2] - q_spec[a + 2]) / max(zext[i], 1e-6) > BAD_MESH_RHO),
        })

    def mean_iou(r):
        return round(float(sum(v["iou"] for v in r.values() if v["iou"] is not None) / len(ref)), 3)

    res = {"variant": variant, "push_order": order_by if variant == "push" else None,
           "max_push_m": max_push, "drop_to_contact": drop,
           "n_push_over_cap": sum(1 for v in push.values() if "flag" in v), "lift": lift,
           "n_lifted": sum(1 for v in push.values() if "lift_m" in v),
           "n_unresolved": sum(1 for v in push.values() if not v.get("resolved", True)),
           "search_wall_s": search_wall_s, "search_rollout_s": search_rollout_s if variant == "search" else None,
           "search_seed": search_seed if variant == "search" else None, "n_probable_bad_mesh": int(sum(r["probable_bad_mesh"] for r in rows)),
           "n_unsupported_gt_1cm": sum(1 for v in push.values() if v.get("unsupported_gt_1cm")), "phys": PHYS, "settle_s": SETTLE_S, "moved_threshold_m": MOVED_M, "objects": rows,
           "n_objects": n, "n_moved_gt_2cm_from_start": sum(r["moved_gt_2cm_from_start"] for r in rows),
           "n_moved_gt_2cm_from_spec": sum(r["moved_gt_2cm_from_spec"] for r in rows),
           "max_object_object_pen_at_start_mm": round(1000 * max(
               [v for b in pen_start.values() for k, v in b.items() if k.startswith("o") and k[1:].isdigit()] + [0.0]), 1),
           "iou_start": iou_start, "iou_after_settle": iou_end,
           f"mean_iou_start_over_{len(ref)}_refs": mean_iou(iou_start),
           f"mean_iou_after_settle_over_{len(ref)}_refs": mean_iou(iou_end),
           "settle_wall_s_incl_render": round(wall, 2), "settle_physics_s": round(sim_time, 2),
           "n_hull_geoms": int(sum(1 for g in range(m.ngeom) if m.geom_bodyid[g] in bid and m.geom_contype[g])),
           }
    (out / "settle.json").write_text(json.dumps(res, indent=1))
    if rec:
        np.savez_compressed(out / "traj.npz", qpos=np.array(rec.qpos), qpos_spec=q_spec, qpos_start=q_start)
        for c, fr in rec.frames.items():
            imageio.imwrite(out / f"{c}_start.png", fr[0])
            imageio.imwrite(out / f"{c}_after.png", fr[-1])
            imageio.mimwrite(out / f"settle_{c}.mp4", fr, fps=FPS, quality=7, macro_block_size=1)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--variants", nargs="+", default=["raw"])
    ap.add_argument("--bodies", required=True, help="JSON reference label -> body, as r4_iou.py")
    ap.add_argument("--ref", default="runs/r4-compare/ref_masks_960x540.npz")
    ap.add_argument("--order", choices=["lowest", "area"], default="lowest", help="push placement order")
    ap.add_argument("--max-push", type=float, help="m; objects needing more stay at the spec pose, flagged")
    ap.add_argument("--drop", action="store_true", help="after push: lower each object onto what is below it")
    ap.add_argument("--lift", action="store_true", help="when no push within --max-push clears: lift straight up (stack)")
    ap.add_argument("--search-rollout-s", type=float, default=0.3, help="search variant: rollout length per candidate")
    ap.add_argument("--search-seed", type=int, default=0)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    spec = json.loads(args.spec.read_text())
    ref = dict(np.load(args.ref))
    W, H = 448 * UP, 252 * UP
    for v in args.variants:
        res = run(spec, v, args.out / (v if args.order == "lowest" or v != "push" else "push_area"), W, H,
                  json.loads(args.bodies), ref, order_by=args.order, max_push=args.max_push, drop=args.drop,
                  lift=args.lift, search_rollout_s=args.search_rollout_s, search_seed=args.search_seed)
        print(v, json.dumps({k: res[k] for k in res if k not in ("objects", "iou_start", "iou_after_settle", "phys")}))
        for r in res["objects"]:
            print(" ", r["label"], r["max_pen_at_spec_pose_mm"], r["max_pen_at_start_mm"], r["push"] and r["push"]["norm_m"],
                  r["displacement_from_start_m"], r["displacement_from_spec_m"], r["rotation_from_start_deg"])
    write_manifest(args.out, sys.executable, {"phys": PHYS, "settle_s": SETTLE_S, "spec": str(args.spec)})


if __name__ == "__main__":
    main()

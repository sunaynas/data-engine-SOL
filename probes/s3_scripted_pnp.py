"""S3 scripted executor probe: one stock RoboCasa pick-and-place, hand-written OSC waypoints, no planner.

Task: PickPlaceCounterToSink (stock; object, layout and style sampled by the env from the seed). Robot: PandaOmron
with base and torso actions held at zero, so only the arm and gripper move. Waypoints (fall-sprint-plan S3):
above object -> descend -> close -> lift -> above sink basin -> descend -> open -> retreat up.
Success is the env's own _check_success() (object at least partly inside the sink AND gripper > 0.25 m from it),
not "gripper closed". Every seed tried is logged with the stage where it failed; nothing is dropped.

Known issue (2026-11-01): the same --seeds value does NOT always give the same scene. Run alone, seed 2 placed the
tangerine left or right of the sink on different runs (0.44 vs 0.85 m from the gripper; bimodal). Pinning
PYTHONHASHSEED, np.random.seed/random.seed and RoboCasa's unseeded np.random.default_rng() fallbacks did not fix it;
the cause is not found (suspect: iteration over sets of Python objects, whose order follows memory addresses).
Each trial therefore logs obj_start/layout/style so a result can be matched to its scene.

Verified at runtime against robosuite 5ce6643 / robocasa 4f8a298 (2026-11-01): action_dim 12, composite split
right arm OSC (0,6) delta in the *base* frame, output_max 0.05 m / 0.5 rad; right_gripper (6,7), -1 open / +1 close;
base (7,10); torso (10,11). Sink interior from Fixture.get_int_sites(relative=False) -> (p0, px, py, pz) per basin.

  python probes/s3_scripted_pnp.py --seeds 0 1 2 3 4  ->  runs/s3-scripted/{trials.jsonl, seed<k>.mp4}
"""
import argparse
import json
import os
import subprocess
from pathlib import Path


os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")

import numpy as np
import robocasa  # noqa: F401
import robosuite
from robosuite.controllers import load_composite_controller_config

ap = argparse.ArgumentParser()
ap.add_argument("--seeds", type=int, nargs="+", default=[0])
ap.add_argument("--out", default="runs/s3-scripted")
ap.add_argument("--size", type=int, default=384)
ap.add_argument("--style-ids", type=int, nargs="+", default=list(range(1, 11)),
                help="1-10 = the test-split styles, 11-60 = train; train styles need the tex_generative pack (env/fetch_robocasa_assets.sh)")
args = ap.parse_args()

TASK, ROBOT = "PickPlaceCounterToSink", "PandaOmron"
CAMS = ("robot0_agentview_center", "robot0_eye_in_hand")
POS_MAX, ROT_MAX = 0.05, 0.5          # OSC output_max (m, rad) per step at |action| = 1
ARM, GRIP = slice(0, 6), 6
OPEN, CLOSE = -1.0, 1.0
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)


def run_trial(seed):
    env = robosuite.make(
        env_name=TASK, robots=ROBOT,
        controller_configs=load_composite_controller_config(controller=None, robot=ROBOT),
        has_renderer=False, has_offscreen_renderer=True, renderer="mujoco", use_camera_obs=False,
        ignore_done=True, seed=seed, style_ids=args.style_ids,
    )
    env.reset()
    robot = env.robots[0]
    eef_site = robot.eef_site_id["right"]
    base_body = env.sim.model.body_name2id(robot.robot_model.root_body)
    obj_body = env.obj_body_id["obj"]
    frames, log = [], {"seed": seed, "task": TASK, "lang": env.get_ep_meta()["lang"],
                       "object": env.objects["obj"].name, "layout_id": getattr(env, "layout_id", None), "style_id": getattr(env, "style_id", None)}

    def eef():
        return env.sim.data.site_xpos[eef_site].copy()

    def obj():
        return env.sim.data.body_xpos[obj_body].copy()

    def act(target, grip, rot_gain=1.0):
        """One OSC step toward a world-frame point, keeping the gripper pointing straight down."""
        Rb = env.sim.data.body_xmat[base_body].reshape(3, 3)
        a = np.zeros(env.action_dim)
        if target is not None:
            a[0:3] = np.clip(Rb.T @ (target - eef()) / POS_MAX * 1.5, -1, 1)
        z = env.sim.data.site_xmat[eef_site].reshape(3, 3)[:, 2]
        axis = np.cross(z, [0.0, 0.0, -1.0])
        ang = np.arctan2(np.linalg.norm(axis), z @ [0.0, 0.0, -1.0])
        if ang > 1e-4:
            a[3:6] = np.clip(Rb.T @ (axis / np.linalg.norm(axis) * ang) / ROT_MAX * rot_gain, -1, 1)
        a[GRIP] = grip
        env.step(a)
        frames.append(np.concatenate([env.sim.render(args.size, args.size, camera_name=c)[::-1] for c in CAMS], 1))

    def go(target, grip, n, tol=0.01):
        for _ in range(n):
            act(target, grip)
            if np.linalg.norm(target - eef()) < tol:
                return True
        return False

    def hold(grip, n):
        for _ in range(n):
            act(None, grip)

    # sink target: centre of the basin nearest the object, dropped from above its rim
    basins = {k: (p0, (px - p0) + (py - p0) + (pz - p0)) for k, (p0, px, py, pz) in env.sink.get_int_sites(relative=False).items()}
    centres = {k: p0 + d / 2 for k, (p0, d) in basins.items()}
    o0 = obj()
    basin = min(centres, key=lambda k: np.linalg.norm(centres[k][:2] - o0[:2]))
    rim_z = max(p0[2] + d[2] for p0, d in basins.values())
    drop = np.array([centres[basin][0], centres[basin][1], rim_z + 0.06])
    log.update(basin=basin, obj_start=o0.round(3).tolist(), eef_start=eef().round(3).tolist(),
               obj_to_eef_xy_m=round(float(np.linalg.norm(o0[:2] - eef()[:2])), 3))

    stages = []
    hold(OPEN, 15)                                                     # straighten the wrist
    stages.append(("above_object", go(o0 + [0, 0, 0.15], OPEN, 150)))
    stages.append(("descend", go(obj() + [0, 0, 0.005], OPEN, 100, tol=0.008)))
    log["at_close_eef_minus_obj"] = (eef() - obj()).round(3).tolist()
    hold(CLOSE, 25)                                                    # close
    gq = env.sim.data.qpos[robot._ref_gripper_joint_pos_indexes["right"]]
    log["finger_qpos_after_close"] = np.round(gq, 4).tolist()
    lift_from = obj()
    stages.append(("lift", go(eef() + [0, 0, 0.20], CLOSE, 80)))
    lifted = float(obj()[2] - lift_from[2])
    stages.append(("grasp_held", lifted > 0.10))
    stages.append(("above_sink", go(np.array([drop[0], drop[1], eef()[2]]), CLOSE, 150)))
    stages.append(("descend_to_sink", go(drop, CLOSE, 80)))
    hold(OPEN, 20)                                                     # open
    stages.append(("retreat", go(eef() + [0, 0, 0.30], OPEN, 60)))
    hold(OPEN, 20)                                                     # let the object settle

    success = bool(env._check_success())
    first_fail = next((s for s, ok in stages if not ok), None)  # within tolerance; a miss is not a failure by itself
    log.update(waypoint_reached={s: bool(ok) for s, ok in stages}, first_missed_waypoint=first_fail, object_lift_m=round(lifted, 3),
               obj_end=obj().round(3).tolist(), success=success, n_steps=len(frames))
    env.close()

    vid = out / f"seed{seed}.mp4"
    h, w, _ = frames[0].shape
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                          "-r", "20", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24",
                          "-threads", "2", str(vid)], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(np.ascontiguousarray(f).tobytes())
    p.stdin.close()
    p.wait()
    log["video"] = str(vid)
    return log


with open(out / "trials.jsonl", "a") as fh:
    for s in args.seeds:
        try:
            rec = run_trial(s)
        except ValueError as e:  # e.g. a style that needs the tex_generative pack, which is not on disk
            rec = {"seed": s, "task": TASK, "success": False, "first_missed_waypoint": "scene_asset_missing",
                   "error": str(e)[:300], "waypoint_reached": {}, "object": None, "obj_to_eef_xy_m": None, "object_lift_m": None}
        fh.write(json.dumps(rec, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")
        print(json.dumps({k: rec.get(k) for k in ("seed", "lang", "obj_to_eef_xy_m", "first_missed_waypoint",
                                                  "object_lift_m", "success")}, default=str), flush=True)

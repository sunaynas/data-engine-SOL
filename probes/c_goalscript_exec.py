"""Task C: execute a hand-written GoalScript file in a stock RoboCasa kitchen with OSC waypoints.

Waypoints come from the script's steps, in the script's order, by canonical verb:
  reach -> above object, descend | grasp -> close, lift | place -> above target, descend | release -> open, retreat, settle.
Grounding reads the script: the object noun selects the scene's obj_groups and is then looked up among the objects
actually in the scene; the target noun picks the RoboCasa task, because each target needs its own native success check:
  sink  -> PickPlaceCounterToSink (object starts on the counter)
  plate -> PickPlaceSinkToCounter (object starts in the sink; RoboCasa has no counter-to-plate task)
A noun with no RoboCasa category still builds a scene (obj_groups="all"), finds no match and is counted as
wrong_object_grounded with no rollout. Success is always the env's own _check_success().

Writes per episode: raw/<script>/seed<k>/{ep_meta.json, model.xml.gz, states.npz, lowdim.npz, frames_lossless.mkv (successes,
removed after LeRobot conversion)} and videos/<script>_seed<k>.mp4 with the script panel. Robot is PandaOmron with base
and torso actions 0, as in probes/s3_scripted_pnp.py. Uses the `ie` env; pydantic is not in it, so the schema check runs
in `ie-extract`.
"""
import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")

import numpy as np
import robocasa  # noqa: F401
import robosuite
from PIL import Image, ImageDraw, ImageFont
from robosuite.controllers import load_composite_controller_config

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric

REPO = Path(__file__).resolve().parents[1]
SCHEMA_PY = Path.home() / "miniconda3/envs/ie-extract/bin/python"
ROBOT = "PandaOmron"
TASK_FOR_TARGET = {"sink": "PickPlaceCounterToSink", "plate": "PickPlaceSinkToCounter"}
SYNONYMS = {"pepper": "bell_pepper", "bellpepper": "bell_pepper", "mandarin": "tangerine", "clementine": "tangerine"}
DATASET_CAMS = ("robot0_agentview_left", "robot0_eye_in_hand", "robot0_agentview_right")  # protocol §4
VIDEO_CAMS = ("robot0_agentview_center", "robot0_eye_in_hand")
POS_MAX, ROT_MAX = 0.05, 0.5
OPEN, CLOSE = -1.0, 1.0
LIFT_OK_M, HELD_M, REACH_OK_M, TARGET_XY_OK_M = 0.10, 0.08, 0.03, 0.05
CARRY_CLEARANCE_M = 0.12
CARRY_SPEED = 0.4  # fraction of OSC output_max while holding; at 1.0 objects slipped out on long sideways moves (v1 run)
FONT = ImageFont.load_default(size=15)
FONT_B = ImageFont.load_default(size=17)


def load_script(path):
    code = ("import sys;sys.path.insert(0,sys.argv[1]);from ie_core.schema import GoalScript;"
            "GoalScript.model_validate_json(open(sys.argv[2]).read())")
    subprocess.run([str(SCHEMA_PY), "-c", code, str(REPO), str(path)], check=True, capture_output=True)
    return json.loads(Path(path).read_text())


def noun_to_category(noun, categories):
    key = noun.strip().lower().replace(" ", "_").replace("-", "_")
    key = SYNONYMS.get(key, key)
    return key if key in categories else None


def script_nouns(script):
    objects = {s["args"]["object"] for s in script["steps"] if s["args"]["object"]}
    targets = {s["args"]["target"] for s in script["steps"] if s["args"]["target"]}
    if len(objects) != 1 or len(targets) != 1:
        raise ValueError(f"executor handles one object and one target, got {objects}, {targets}")
    return objects.pop(), targets.pop()


class Panel:
    """Side panel with the script text and the current step highlighted."""

    def __init__(self, script, seed, height, width=340):
        self.script, self.seed, self.h, self.w = script, seed, height, width

    def render(self, current, n_step, note=""):
        im = Image.new("RGB", (self.w, self.h), (24, 26, 32))
        d = ImageDraw.Draw(im)
        y = 8
        d.text((10, y), f"{self.script['script_id']}", fill=(150, 200, 255), font=FONT)
        y += 22
        d.text((10, y), f"goal script input, seed {self.seed}", fill=(170, 170, 170), font=FONT)
        y += 28
        words, line = self.script["language"]["instruction"].split(), ""
        for w in words:
            if d.textlength(line + " " + w, font=FONT) > self.w - 20:
                d.text((10, y), line, fill=(235, 235, 235), font=FONT)
                y += 20
                line = w
            else:
                line = (line + " " + w).strip()
        d.text((10, y), line, fill=(235, 235, 235), font=FONT)
        y += 34
        for s in self.script["steps"]:
            args = s["args"]["object"] + (f" -> {s['args']['target']}" if s["args"]["target"] else "")
            text = f"{s['step_id']} {s['verb']['canonical']}: {args}"
            if s["step_id"] == current:
                d.rectangle((6, y - 3, self.w - 6, y + 23), fill=(240, 190, 40))
                d.text((10, y), text, fill=(0, 0, 0), font=FONT_B)
            else:
                d.text((10, y), text, fill=(190, 190, 190), font=FONT)
            y += 32
        d.text((10, self.h - 50), f"control step {n_step}", fill=(150, 150, 150), font=FONT)
        d.text((10, self.h - 28), note, fill=(120, 240, 120) if "True" in note else (250, 150, 110), font=FONT_B)
        return np.asarray(im)


def write_video(frames, path, lossless=False):
    h, w, _ = frames[0].shape
    codec = ["-c:v", "libx264rgb", "-qp", "0", "-preset", "veryfast"] if lossless else ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "26"]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "20",
                          "-i", "-", *codec, "-threads", "2", str(path)], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(np.ascontiguousarray(f).tobytes())
    p.stdin.close()
    p.wait()


def run_trial(script, seed, categories, args, out):
    obj_noun, tgt_noun = script_nouns(script)
    sid = script["script_id"]
    category = noun_to_category(obj_noun, categories)
    rec = {"script_id": sid, "seed": seed, "object_noun": obj_noun, "target_noun": tgt_noun, "category": category}
    task = TASK_FOR_TARGET.get(tgt_noun)
    if task is None:
        return {**rec, "success": False, "failure": "wrong_object_grounded", "detail": f"no task for target '{tgt_noun}'"}
    bad = [s["step_id"] for s in script["steps"] if s["verb"]["canonical"] == "unsupported"]
    if bad:
        return {**rec, "success": False, "failure": "unsupported_verb", "detail": str(bad)}
    env = robosuite.make(
        env_name=task, robots=ROBOT, obj_groups=category or "all",
        controller_configs=load_composite_controller_config(controller=None, robot=ROBOT),
        has_renderer=False, has_offscreen_renderer=True, renderer="mujoco", use_camera_obs=False,
        ignore_done=True, seed=seed, style_ids=list(range(1, 11)),
    )
    obs = env.reset()
    ep_meta = env.get_ep_meta()
    scene = {c["name"]: str(c["info"]["cat"]) for c in ep_meta["object_cfgs"]}
    rec.update(task=task, layout_id=ep_meta.get("layout_id"), style_id=ep_meta.get("style_id"), scene_objects=scene,
               env_lang=ep_meta.get("lang"))
    raw = out / "raw" / sid / f"seed{seed}"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "ep_meta.json").write_text(json.dumps(ep_meta, indent=1, default=str))
    with gzip.open(raw / "model.xml.gz", "wt") as f:
        f.write(env.sim.model.get_xml())

    matches = [name for name, cat in scene.items() if category and cat == category]
    if not matches:
        env.close()
        return {**rec, "success": False, "failure": "wrong_object_grounded",
                "detail": f"no scene object matches '{obj_noun}'; scene has {sorted(set(scene.values()))}"}
    # With several of the category in the scene the script cannot say which; take the nearest to the gripper.
    robot = env.robots[0]
    eef_site = robot.eef_site_id["right"]
    base_body = env.sim.model.body_name2id(robot.robot_model.root_body)
    eef = lambda: env.sim.data.site_xpos[eef_site].copy()
    grounded = min(matches, key=lambda n: np.linalg.norm(env.sim.data.body_xpos[env.obj_body_id[n]] - eef()))
    rec["grounded_object"] = grounded
    obj_body = env.obj_body_id[grounded]
    obj = lambda: env.sim.data.body_xpos[obj_body].copy()

    if tgt_noun == "sink":
        basins = {k: (p0, (px - p0) + (py - p0) + (pz - p0)) for k, (p0, px, py, pz) in env.sink.get_int_sites(relative=False).items()}
        centres = {k: p0 + d / 2 for k, (p0, d) in basins.items()}
        basin = min(centres, key=lambda k: np.linalg.norm(centres[k][:2] - obj()[:2]))
        rim_z = max(p0[2] + d[2] for p0, d in basins.values())
        rec["grounded_target"] = f"sink basin {basin}"
        target_eef = lambda: np.array([centres[basin][0], centres[basin][1], rim_z + 0.06])
    else:
        plates = [n for n, c in scene.items() if c == "plate"]
        if not plates:
            env.close()
            return {**rec, "success": False, "failure": "wrong_object_grounded", "detail": "no plate in scene"}
        plate = plates[0]
        rec["grounded_target"] = plate
        plate_top = float(env.sim.data.body_xpos[env.obj_body_id[plate]][2] + env.objects[plate].top_offset[2])
        obj_half = float(-env.objects[grounded].bottom_offset[2])
        p_xy = env.sim.data.body_xpos[env.obj_body_id[plate]][:2].copy()
        # eef height that leaves the held object's underside 3 cm above the plate
        target_eef = lambda: np.array([p_xy[0], p_xy[1], plate_top + 0.03 + obj_half + (eef()[2] - obj()[2])])

    frames_ds, frames_vid, states, lowdim_state, actions, rewards = [], [], [], [], [], []
    panel = Panel(script, seed, args.size)
    current = [script["steps"][0]["step_id"]]
    step_log = []
    last_obs = [obs]

    def render_all(note=""):
        frames_ds.append(np.stack([env.sim.render(256, 256, camera_name=c)[::-1] for c in DATASET_CAMS]))
        v = [env.sim.render(args.size, args.size, camera_name=c)[::-1] for c in VIDEO_CAMS]
        frames_vid.append(np.concatenate(v + [panel.render(current[0], len(frames_vid), note)], 1))

    def act(target, grip, speed=1.0):
        Rb = env.sim.data.body_xmat[base_body].reshape(3, 3)
        a = np.zeros(env.action_dim)
        if target is not None:
            a[0:3] = np.clip(Rb.T @ (target - eef()) / POS_MAX * 1.5, -speed, speed)
        z = env.sim.data.site_xmat[eef_site].reshape(3, 3)[:, 2]
        axis = np.cross(z, [0.0, 0.0, -1.0])
        ang = np.arctan2(np.linalg.norm(axis), z @ [0.0, 0.0, -1.0])
        if ang > 1e-4:
            a[3:6] = np.clip(Rb.T @ (axis / np.linalg.norm(axis) * ang) / ROT_MAX, -1, 1)
        a[6] = grip
        render_all()
        states.append(env.sim.get_state().flatten())
        o = last_obs[0]
        lowdim_state.append(np.concatenate([o["robot0_base_pos"], o["robot0_base_quat"], o["robot0_base_to_eef_pos"],
                                            o["robot0_base_to_eef_quat"], o["robot0_gripper_qpos"]]))
        actions.append(a)
        next_obs, r, _, _ = env.step(a)
        last_obs[0] = next_obs
        rewards.append(float(r))

    def go(target, grip, n, tol=0.01, speed=1.0):
        for _ in range(n):
            act(target, grip, speed)
            if np.linalg.norm(target - eef()) < tol:
                return True
        return False

    def hold(grip, n):
        for _ in range(n):
            act(None, grip)

    reached, measures = {}, {}
    o0, eef_start = obj(), eef()
    rec.update(obj_start=o0.round(3).tolist(), eef_start=eef().round(3).tolist(),
               obj_to_eef_xy_m=round(float(np.linalg.norm(o0[:2] - eef()[:2])), 3))
    for step in script["steps"]:
        verb = step["verb"]["canonical"]
        current[0] = step["step_id"]
        step_log.append({"step_id": step["step_id"], "verb": verb, "first_control_step": len(actions)})
        if verb == "reach":
            hold(OPEN, 15)
            reached["above_object"] = go(obj() + [0, 0, 0.15], OPEN, 150)
            reached["descend"] = go(obj() + [0, 0, 0.005], OPEN, 100, tol=0.008)
            measures["at_close_eef_minus_obj"] = (eef() - obj()).round(3).tolist()
        elif verb == "grasp":
            hold(CLOSE, 25)
            lift_from = obj()
            reached["lift"] = go(eef() + [0, 0, 0.20], CLOSE, 80)
            measures["object_lift_m"] = round(float(obj()[2] - lift_from[2]), 3)
        elif verb == "place":
            t = target_eef()
            # from a sink floor the 20 cm lift only reaches rim height; rise clear before moving sideways
            carry_z = max(eef()[2], t[2] + CARRY_CLEARANCE_M)
            go(np.array([eef()[0], eef()[1], carry_z]), CLOSE, 80, speed=CARRY_SPEED)
            reached["above_target"] = go(np.array([t[0], t[1], carry_z]), CLOSE, 300, speed=CARRY_SPEED)
            reached["descend_to_target"] = go(target_eef(), CLOSE, 120, speed=CARRY_SPEED)
            measures["eef_obj_dist_before_release_m"] = round(float(np.linalg.norm(eef() - obj())), 3)
            measures["eef_xy_to_target_at_release_m"] = round(float(np.linalg.norm(eef()[:2] - t[:2])), 3)
        elif verb == "release":
            hold(OPEN, 20)
            # up first, then back toward the start pose: at full stretch the arm cannot rise 30 cm straight up
            go(eef() + [0, 0, 0.08], OPEN, 30)
            reached["retreat"] = go(eef_start, OPEN, 150, tol=0.03)
            hold(OPEN, 20)
        else:
            raise ValueError(f"unknown verb {verb}")
    success = bool(env._check_success())
    far = float(np.linalg.norm(eef() - env.sim.data.body_xpos[env.obj_body_id["obj"]]))
    for _ in range(20):  # hold the verdict on screen; not recorded in the dataset
        frames_vid.append(np.concatenate([env.sim.render(args.size, args.size, camera_name=c)[::-1] for c in VIDEO_CAMS] +
                                         [panel.render(current[0], len(actions), f"_check_success() = {success}")], 1))
    obj_end = obj().round(3).tolist()
    env.close()

    lift = measures.get("object_lift_m", 0.0)
    at_close = float(np.linalg.norm(measures.get("at_close_eef_minus_obj", [9, 9, 9])))
    if success:
        failure, detail = None, None
    elif grounded != "obj":
        failure, detail = "wrong_object_grounded", f"grounded {grounded}, native check watches obj"
    elif at_close > REACH_OK_M:
        failure, detail = "unreachable", f"gripper {round(at_close, 3)} m from object at close; started {rec['obj_to_eef_xy_m']} m away"
    elif lift < LIFT_OK_M:
        failure, detail = "missed_grasp", f"object rose {lift} m"
    elif measures.get("eef_obj_dist_before_release_m", 0) > HELD_M:
        failure, detail = "dropped", f"{measures['eef_obj_dist_before_release_m']} m from gripper before release"
    elif measures.get("eef_xy_to_target_at_release_m", 0) > TARGET_XY_OK_M:
        failure, detail = "unreachable", f"released {measures['eef_xy_to_target_at_release_m']} m short of the target"
    else:
        failure, detail = "released_but_check_false", f"object ended at {obj_end}, gripper {round(far, 3)} m away"
    rec.update(success=success, failure=failure, detail=detail, waypoint_reached=reached, **measures, obj_end=obj_end,
               n_steps=len(actions), steps=step_log)
    np.savez_compressed(raw / "states.npz", states=np.array(states))
    np.savez_compressed(raw / "lowdim.npz", state=np.array(lowdim_state), action=np.array(actions), reward=np.array(rewards, dtype=np.float32))
    (raw / "goal_script.json").write_text(json.dumps(script, indent=1))
    (raw / "result.json").write_text(json.dumps(rec, indent=1, default=str))
    if success:
        # lossless, 3 cameras side by side (768x256), decoded by c_to_lerobot.py and removed after conversion: raw arrays
        # were ~300 MB per episode, too much on a disk with ~20 GB free
        write_video([np.concatenate(list(f), 1) for f in frames_ds], raw / "frames_lossless.mkv", lossless=True)
    vid = out / "videos" / f"{sid}_seed{seed}.mp4"
    vid.parent.mkdir(exist_ok=True)
    write_video(frames_vid, vid)
    rec["video"] = str(vid.relative_to(out))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scripts", nargs="+", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(10)))
    ap.add_argument("--out", default="runs/c-goalscript-exec")
    ap.add_argument("--size", type=int, default=320)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    categories = json.loads((REPO / "data/robocasa_categories.json").read_text())["categories"]
    for path in args.scripts:
        script = load_script(path)
        for seed in args.seeds:
            if shutil.disk_usage(out).free < 4e9:
                raise SystemExit(f"under 4 GB free, stopping before {script['script_id']} seed {seed}")
            t0 = time.time()
            try:
                rec = run_trial(script, seed, categories, args, out)
            except ValueError as e:  # scene sampling or asset errors are counted, never dropped
                rec = {"script_id": script["script_id"], "seed": seed, "success": False, "failure": "scene_error", "detail": str(e)[:300]}
            rec["wall_s"] = round(time.time() - t0, 1)
            with open(out / "trials.jsonl", "a") as f:
                f.write(json.dumps(rec, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")
            metric(out, "C.rollout", f"{script['script_id']}/seed{seed}", "success", bool(rec["success"]))
            print(json.dumps({k: rec.get(k) for k in ("script_id", "seed", "style_id", "grounded_object", "n_steps", "success", "failure", "detail", "wall_s")}, default=str), flush=True)


if __name__ == "__main__":
    main()

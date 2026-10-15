"""Throwaway demo: the PandaOmron in a RoboCasa kitchen reaches for the task object, closes, lifts, lets go.
A rough preview of S3's scripted executor (proportional OSC deltas, top-down approach, no planning).

  python probes/s1_demo_reach.py  ->  docs/sessions/s1-frames/demo_reach.mp4
"""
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

OUT = Path("docs/sessions/s1-frames/demo_reach.mp4")
SIZE = 384
CAMS = ("robot0_agentview_center", "robot0_eye_in_hand")
OSC_MAX = 0.05  # m per step at |action| = 1 (default Panda OSC output_max)

env = robosuite.make(
    env_name="PickPlaceCounterToCabinet", robots="PandaOmron",
    controller_configs=load_composite_controller_config(controller=None, robot="PandaOmron"),
    has_renderer=False, has_offscreen_renderer=True, renderer="mujoco", use_camera_obs=False,
    ignore_done=True, seed=0, layout_ids=1, style_ids=1,
)
env.reset()
robot = env.robots[0]
eef_site = robot.eef_site_id["right"]
base_body = env.sim.model.body_name2id(robot.robot_model.root_body)
obj_body = env.obj_body_id["obj"]
frames = []


def eef():
    return env.sim.data.site_xpos[eef_site].copy()


def step(target_world, grip, n, tol=0.01):
    """Move the gripper toward a world-frame point for up to n steps (OSC deltas are in the base frame)."""
    for _ in range(n):
        R = env.sim.data.body_xmat[base_body].reshape(3, 3)
        d = R.T @ (target_world - eef())
        a = np.zeros(env.action_dim)
        a[0:3] = np.clip(d / OSC_MAX * 1.5, -1, 1)
        a[6] = grip
        env.step(a)
        frames.append(np.concatenate([env.sim.render(SIZE, SIZE, camera_name=c)[::-1] for c in CAMS], axis=1))
        if tol and np.linalg.norm(target_world - eef()) < tol:
            break


obj0 = env.sim.data.body_xpos[obj_body].copy()
print("eef", eef().round(3), "object", obj0.round(3))
step(obj0 + [0, 0, 0.20], -1, 120)            # above the object, gripper open
step(obj0 + [0, 0, 0.01], -1, 80)             # descend
step(eef(), +1, 25, tol=0)                    # close
step(obj0 + [0, 0, 0.25], +1, 80)             # lift
obj1 = env.sim.data.body_xpos[obj_body].copy()
step(eef(), -1, 20, tol=0)                    # let go
print(f"object lifted {obj1[2] - obj0[2]:+.3f} m; {len(frames)} frames")

OUT.parent.mkdir(parents=True, exist_ok=True)
h, w, _ = frames[0].shape
p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "20",
                      "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "26", "-threads", "2", str(OUT)],
                     stdin=subprocess.PIPE)
for f in frames:
    p.stdin.write(np.ascontiguousarray(f).tobytes())
p.stdin.close()
p.wait()
print("wrote", OUT, OUT.stat().st_size // 1024, "KB")
env.close()

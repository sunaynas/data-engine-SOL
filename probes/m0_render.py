"""M0 probe: a RoboCasa kitchen with a fixed-base Panda renders clean frames headless (build-plan §3 M0).

One mode per process, because the trimesh probe (robosuite #798) is about import order:
  --trimesh none   never import trimesh
  --trimesh top    import trimesh before robosuite / env construction (the documented workaround)
  --trimesh after  import trimesh after env construction (the reported failure mode)
Every mode uses the same seed, scene and action sequence, so the frames are directly comparable;
`--compare` diffs the saved runs pixel by pixel.

Run from the repo root, e.g.
  MUJOCO_EGL_DEVICE_ID=0 python probes/m0_render.py --trimesh top
  python probes/m0_render.py --compare
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

# EGL device 0 is the RTX 4090 on this box; device 2 is Mesa llvmpipe (software). Pin it explicitly.
os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", os.environ["MUJOCO_EGL_DEVICE_ID"])

ap = argparse.ArgumentParser()
ap.add_argument("--trimesh", choices=["none", "top", "after"], default="top")
ap.add_argument("--steps", type=int, default=100)
ap.add_argument("--size", type=int, default=256)
ap.add_argument("--env", default="PickPlaceCounterToCabinet")
# robocasa 4f8a298: Kitchen._reset_internal -> set_robot_base writes mobilebase0_* joints unconditionally,
# so a fixed-base "Panda" raises ValueError at reset. PandaOmron is the Panda on RoboCasa's mobile base.
ap.add_argument("--robot", default="PandaOmron")
ap.add_argument("--out", default="data/m0")
ap.add_argument("--compare", action="store_true")
args = ap.parse_args()

NOISE_FLOOR_STD = 5.0  # per-frame pixel std (0-255); a blank or flat-fill frame sits far below this

if args.trimesh == "top" and not args.compare:
    import trimesh  # noqa: F401  (before any EGL context exists)

import numpy as np
from PIL import Image


def frame_stats(frames):
    f = frames.astype(np.float32)
    lap = np.abs(4 * f[:, 1:-1, 1:-1] - f[:, :-2, 1:-1] - f[:, 2:, 1:-1] - f[:, 1:-1, :-2] - f[:, 1:-1, 2:])
    return {
        "per_frame_std_min": float(f.reshape(len(f), -1).std(axis=1).min()),
        "per_frame_std_mean": float(f.reshape(len(f), -1).std(axis=1).mean()),
        "mean_intensity": float(f.mean()),
        "laplacian_mean": float(lap.mean()),  # high-frequency energy; noise injection inflates it
    }


def compare(out):
    runs = {m: np.load(Path(out) / m / "frames.npz")["frames"] for m in ("none", "top", "after")
            if (Path(out) / m / "frames.npz").exists()}
    report = {m: frame_stats(f) for m, f in runs.items()}
    ref = runs.get("none")
    if ref is not None:
        for m, f in runs.items():
            d = np.abs(f.astype(np.int16) - ref.astype(np.int16))
            report[m]["vs_none_mean_abs_diff"] = float(d.mean())
            report[m]["vs_none_max_abs_diff"] = int(d.max())
            report[m]["vs_none_frac_pixels_diff_gt_8"] = float((d.max(axis=-1) > 8).mean())
    print(json.dumps(report, indent=2))
    (Path(out) / "compare.json").write_text(json.dumps(report, indent=2))


if args.compare:
    compare(args.out)
    sys.exit(0)

import robosuite
from robosuite.controllers import load_composite_controller_config
import robocasa  # noqa: F401  (registers kitchen envs; asserts mujoco/numpy pins)

out = Path(args.out) / args.trimesh
out.mkdir(parents=True, exist_ok=True)

t0 = time.time()
env = robosuite.make(
    env_name=args.env,
    robots=args.robot,
    controller_configs=load_composite_controller_config(controller=None, robot=args.robot),
    has_renderer=False,
    has_offscreen_renderer=True,
    renderer="mujoco",
    use_camera_obs=False,
    ignore_done=True,
    seed=0,
    layout_ids=1,
    style_ids=1,
)
env.reset()
t_build = time.time() - t0

if args.trimesh == "after":
    import trimesh  # noqa: F401,F811  (after the EGL context exists: the #798 failure mode)

cams = list(env.sim.model.camera_names)
cam = next((c for c in ("robot0_agentview_left", "robot0_agentview_center", "frontview") if c in cams), cams[0])

from OpenGL import GL  # noqa: E402

rng = np.random.default_rng(0)
low, high = env.action_spec
frames = []
t1 = time.time()
for _ in range(args.steps):
    env.step(rng.uniform(low, high) * 0.3)
    img = env.sim.render(args.size, args.size, camera_name=cam)[::-1]  # MuJoCo renders bottom-up
    frames.append(img)
t_loop = time.time() - t1
gl_renderer = GL.glGetString(GL.GL_RENDERER).decode()  # the context the last render used
frames = np.stack(frames)

np.savez_compressed(out / "frames.npz", frames=frames)
for i in (0, args.steps // 2, args.steps - 1):
    Image.fromarray(frames[i]).save(out / f"frame_{i:03d}.png")

stats = frame_stats(frames)
result = {
    "mode": args.trimesh, "env": args.env, "robot": args.robot, "camera": cam, "cameras": cams,
    "size": args.size, "steps": args.steps, "gl_renderer": gl_renderer,
    "MUJOCO_EGL_DEVICE_ID": os.environ["MUJOCO_EGL_DEVICE_ID"],
    "build_s": round(t_build, 1), "render_loop_s": round(t_loop, 1),
    "noise_floor_std": NOISE_FLOOR_STD, **stats,
    "versions": {"robosuite": robosuite.__version__, "robocasa": robocasa.__version__,
                 "mujoco": __import__("mujoco").__version__, "numpy": np.__version__},
}
(out / "result.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
env.close()

assert "llvmpipe" not in gl_renderer.lower(), f"software rendering: {gl_renderer}"
assert stats["per_frame_std_min"] > NOISE_FLOOR_STD, f"frame below noise floor: {stats}"
print("M0 PASS" if args.trimesh != "after" else "rendered (compare against 'none' with --compare)")

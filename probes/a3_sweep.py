"""A3 (CPU): placement tolerance and friction sweep on the demo-calibrated PennPAL scene. Rules: report §A3.

Computes the four directions (ray, closing, across, vertical) at the tape's start position, then runs
d1_droid_replay.py --no-video for every (direction, offset, force) and every (friction, force), plain and assisted,
N_PAR at a time. Results: <out>/sweep.json (+ each run's replay.json).
"""
import argparse
import itertools
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import h5py
import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from d1_droid_replay import scale_spec  # noqa: E402
from robosuite.models.grippers import NullGripper  # noqa: E402
from robosuite.models.robots import Panda  # noqa: E402

PY = str(Path.home() / "miniconda3/envs/ie/bin/python")
OFFS = [-0.03, -0.02, -0.01, -0.005, 0.005, 0.01, 0.02, 0.03]
FORCES = [20, 30, 40]
FRICTIONS = [0.3, 0.5, 0.8, 1.0, 1.5]


def hand_y_world(q, T_wb, roll_deg=0.0):
    """the jaw's closing axis in world: hand y rotated by the mount roll about hand z."""
    r = Panda()
    r.add_gripper(NullGripper())
    m = mujoco.MjSpec.from_string(r.get_xml()).compile()
    d = mujoco.MjData(m)
    jn = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j) or "" for j in range(m.njnt)]
    arm = sorted([j for j, n in enumerate(jn) if n.startswith("robot0_joint")], key=lambda j: int(jn[j][-1]))
    d.qpos[[m.jnt_qposadr[j] for j in arm]] = q
    mujoco.mj_forward(m, d)
    b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "robot0_right_hand")
    base = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "robot0_base")
    Rb = d.xmat[base].reshape(3, 3)
    r = np.radians(roll_deg)
    y_base = Rb.T @ d.xmat[b].reshape(3, 3) @ np.array([-np.sin(r), np.cos(r), 0.0])
    return np.asarray(T_wb)[:3, :3] @ y_base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=Path, default=Path("runs/d2-PennPAL-stereo-spec/scene_spec.json"))
    ap.add_argument("--episode-dir", type=Path, default=Path.home() / "vla-recon/droid/PennPAL")
    ap.add_argument("--karlp", type=Path, default=Path.home() / "vla-recon/droid/karlp")
    ap.add_argument("--baseline", type=Path, default=Path("runs/a3/regress-PJ40/replay.json"))
    ap.add_argument("--extra", default="", help="extra args for every replay (e.g. a gripper mount fix)")
    ap.add_argument("--mount-roll", type=float, default=0.0)
    ap.add_argument("--n-par", type=int, default=3)
    ap.add_argument("--only", default="all", choices=["all", "place", "friction"])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    base = json.loads(a.baseline.read_text())
    s = base["world_scale"]["s"]
    spec = scale_spec(json.loads(a.spec.read_text()), s)
    p = np.asarray(spec["objects"][1]["init_pos"])
    cam = np.asarray(spec["cam2world"])[:3, 3]
    ray = (p - cam) / np.linalg.norm(p - cam)
    f = h5py.File(a.episode_dir / "trajectory.h5")
    k_g = int(np.argmax(f["action/gripper_position"][:] > 0.5))
    hy = hand_y_world(f["observation/robot_state/joint_positions"][k_g], base["T_world_base"], a.mount_roll)
    closing = np.array([hy[0], hy[1], 0.0])
    closing /= np.linalg.norm(closing)
    across = np.cross([0, 0, 1.0], closing)
    dirs = {"ray": ray, "closing": closing, "across": across}
    info = {"scale": s, "tape_start_world": p.tolist(), "camera_world": cam.tolist(), "grasp_step": k_g,
            "hand_y_world_at_grasp": hy.tolist(), "dirs": {k: v.round(4).tolist() for k, v in dirs.items()},
            "vertical": "scene raised by dz relative to the robot", "extra": a.extra, "mount_roll": a.mount_roll}
    common = [PY, "probes/d1_droid_replay.py", "--spec", str(a.spec), "--episode-dir", str(a.episode_dir), "--karlp",
              str(a.karlp), "--object", "o1", "--container", "o0", "--grip", "binary", "--gripper", "parallel",
              "--arm-gravcomp", "--scale", "grasp", "--no-video", "--mount-roll", str(a.mount_roll)] + a.extra.split()
    jobs = []
    if a.only in ("all", "place"):
        for dn, o, F, A in itertools.product(list(dirs) + ["vertical"], OFFS, FORCES, ["none", "weld"]):
            name = f"{dn}{o * 100:+.1f}cm-PJ{F}-{A}"
            extra = (["--shift-scene-z", str(o)] if dn == "vertical" else
                     ["--shift-object", " ".join(f"{x:.5f}" for x in dirs[dn] * o)])
            jobs.append(({"kind": "place", "dir": dn, "offset_m": o, "force": F, "assist": A}, name,
                         extra + ["--pj-force", str(F), "--assist", A]))
    if a.only in ("all", "friction"):
        for mu, F, A in itertools.product(FRICTIONS, FORCES, ["none", "weld"]):
            jobs.append(({"kind": "friction", "mu": mu, "force": F, "assist": A}, f"mu{mu}-PJ{F}-{A}",
                         ["--object-friction", str(mu), "--pj-force", str(F), "--assist", A]))

    def run(j):
        key, name, extra = j
        od = a.out / name
        if not (od / "replay.json").exists():
            subprocess.run(["nice"] + common + extra + ["--out", str(od)], stdout=subprocess.DEVNULL,
                           stderr=open(a.out / f"{name}.err", "w"), check=False)
        try:
            r = json.loads((od / "replay.json").read_text())
        except FileNotFoundError:
            return dict(key, name=name, error=True)
        return dict(key, name=name, success=r["success"], lift_m=r["object_max_lift_m"],
                    grasp_dist_m=r["grasp_site_to_object_com_m"], final_disp_m=r["object_final_displacement_m"],
                    engaged=r["grasp_assist"]["engaged_step"], mu_used=r["a3"]["pad_object_contact_friction_used"],
                    both_pads=(r["grip_force_N"] or {}).get("n_substeps_both_fingers_touching", 0))

    with ThreadPoolExecutor(a.n_par) as ex:
        rows = list(ex.map(run, jobs))
    (a.out / "sweep.json").write_text(json.dumps({"info": info, "rows": rows}, indent=1))
    print(json.dumps(info, indent=1), len(rows), "runs;", sum(r.get("error", False) for r in rows), "errors")


if __name__ == "__main__":
    main()

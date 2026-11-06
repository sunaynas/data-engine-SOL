"""Task C: does the saved scene alone reproduce an episode? Rebuild from extras/ (model.xml.gz, ep_meta.json, states.npz),
following robocasa/scripts/dataset_scripts/playback_dataset.py::reset_to, replay the recorded actions open-loop and call
_check_success(). Physics is not guaranteed to replay exactly, so a mismatch here is a finding about replay, not a relabel."""
import argparse
import gzip
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")

import numpy as np
import robocasa  # noqa: F401
import robosuite
from robosuite.controllers import load_composite_controller_config

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/c-goalscript-exec")
    args = ap.parse_args()
    run = Path(args.run)
    rows = []
    for ex in sorted((run / "episodes/lerobot/extras").glob("episode_*")):
        res = json.loads((ex / "result.json").read_text())
        ep_meta = json.loads((ex / "ep_meta.json").read_text())
        states = np.load(ex / "states.npz")["states"]
        low = np.load(run / "raw" / res["script_id"] / f"seed{res['seed']}" / "lowdim.npz")
        env = robosuite.make(env_name=res["task"], robots="PandaOmron", obj_groups=res["category"],
                             controller_configs=load_composite_controller_config(controller=None, robot="PandaOmron"),
                             has_renderer=False, has_offscreen_renderer=False, use_camera_obs=False, ignore_done=True,
                             seed=res["seed"], style_ids=list(range(1, 11)))
        env.set_ep_meta(ep_meta)
        env.reset()
        with gzip.open(ex / "model.xml.gz", "rt") as f:
            env.reset_from_xml_string(env.edit_model_xml(f.read()))
        env.sim.reset()
        env.sim.set_state_from_flattened(states[0])
        env.sim.forward()
        body = env.obj_body_id["obj"]
        start_err = float(np.linalg.norm(env.sim.data.body_xpos[body] - res["obj_start"]))
        for a in low["action"]:
            env.step(a)
        ok = bool(env._check_success())
        end_err = float(np.linalg.norm(env.sim.data.body_xpos[body] - res["obj_end"]))
        env.close()
        row = {"episode": ex.name, "script_id": res["script_id"], "seed": res["seed"], "obj_start_err_m": round(start_err, 4),
               "replay_success": ok, "obj_end_err_m": round(end_err, 4)}
        rows.append(row)
        metric(run, "C.replay", ex.name, "replay_success", ok)
        print(json.dumps(row), flush=True)
    (run / "replay_check.json").write_text(json.dumps(rows, indent=1))
    print("replayed", len(rows), "success", sum(r["replay_success"] for r in rows), "start_ok", sum(r["obj_start_err_m"] < 0.01 for r in rows))


if __name__ == "__main__":
    main()

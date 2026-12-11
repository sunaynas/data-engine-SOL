"""Release check R2 (recon-fixes.md, rule fd6cfa9): sim only, existing c11 weld replays. Object COM relative to the
sim grip site at the grasp vs at the release step (shift in the grip during the carry), and the final object position
relative to the container box. CPU, read-only."""
import json, sys
from pathlib import Path
import numpy as np
rows = []
for sc in sys.argv[1:]:
    R = Path(f"runs/fix-eye/{sc}/replay/c11_stereo_refit-weld"); rep = json.loads((R / "replay.json").read_text()); z = np.load(R / "traj.npz")
    k = rep["grasp_step"]; g = z["g"]; rel = next((i for i in range(k + 1, len(g)) if g[i] < 0.5), len(g) - 1)
    off_k = z["obj"][k][:3] - z["grip_site"][k]; off_r = z["obj"][rel][:3] - z["grip_site"][rel]
    lo, hi = np.asarray(rep["container_box_world_m"]); fin = np.asarray(rep["object_final_com_world_m"])
    outside = np.maximum(0, np.maximum(lo[:2] - fin[:2], fin[:2] - hi[:2]))  # horizontal distance outside the box, per axis
    rows.append({"scene": sc, "grasp": int(k), "release": int(rel), "success": rep.get("success"),
                 "obj_minus_site_at_grasp_cm": np.round(100 * off_k, 1).tolist(), "obj_minus_site_at_release_cm": np.round(100 * off_r, 1).tolist(),
                 "obj_lift_at_release_cm": round(100 * float(z["obj"][rel][2] - z["obj"][0][2]), 1),
                 "site_minus_box_centre_at_release_cm": np.round(100 * (z["grip_site"][rel][:2] - (lo[:2] + hi[:2]) / 2), 1).tolist(),
                 "final_outside_box_cm": round(100 * float(np.linalg.norm(outside)), 1), "final_height_cm": round(100 * float(fin[2]), 1)})
    print(json.dumps(rows[-1]))
Path("runs/fix/release_sim.json").write_text(json.dumps(rows, indent=1))

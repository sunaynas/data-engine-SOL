"""A5: episodes x conditions table from runs/a5/<scene>/replay/<cond>-<assist>/ (rules fixed in report §A5).

Per replay: success (released with its centre inside the container); otherwise the failure mode:
  never touched   no substep with any pad touching the object
  dropped         touched, but the object never rose >= 2 cm above its start, or it was >= 2 cm up at some step and
                  had fallen back below 2 cm before the release step (first step after the grasp with commanded
                  gripper < 0.5)
  missed          carried (>= 2 cm up at the release step) and released outside the container
  scene broke     (reporting label added 2026-12-09 after episode 8; success counts unchanged) the object or container
                  moved > 5 cm in the settle before the replay, e.g. launched by interpenetration
plus the grip-site-to-object distance at the grasp step. A condition that has no replay (no body / stereo failed) is
listed as "not run" with the reason from frames.txt, never dropped.
Writes <out>.json and <out>.md.
"""
import argparse
import json
from pathlib import Path

import numpy as np

CONDS = ["c1_mono", "c2_mono_robotref", "c3_stereo", "c4_stereo_robotref", "c5_demo"]


def classify(d):
    r = json.loads((d / "replay.json").read_text())
    z = np.load(d / "traj.npz")
    dz = z["obj"][:, 2] - z["obj"][0, 2]
    g = z["g"]
    kg = r["grasp_step"]
    rel = next((k for k in range(kg + 1, len(g)) if g[k] < 0.5), len(g) - 1)
    up = dz >= 0.02
    out = {"success": bool(r["success"]), "grasp_dist_cm": round(100 * r["grasp_site_to_object_com_m"], 1),
           "max_lift_cm": round(100 * r["object_max_lift_m"], 1), "touch_substeps": r.get("n_substeps_any_pad_touching"),
           "assist_engaged": r["grasp_assist"]["engaged_step"], "release_step": int(rel), "scale": r["world_scale"]["s"]}
    sd = r.get("settle_displacement_m", {})
    out["settle_moved_cm"] = {k: round(100 * v, 1) for k, v in sd.items()}
    if r["success"]:
        out["mode"] = "success"
    elif max(sd.values(), default=0) > 0.05:
        out["mode"] = "scene broke"   # an object moved > 5 cm in the settle before the replay (added Dec 9, reporting only)
    elif not r.get("n_substeps_any_pad_touching"):
        out["mode"] = "never touched"
    elif not up.any() or not up[rel]:
        out["mode"] = "dropped"
    else:
        out["mode"] = "missed"
    return out


def why_not_run(info, cond):
    """reason a condition has no replay, from the chain's frames.txt"""
    if info == "no chain run":
        return "no scene"
    if "->none" in info and "by-eye" not in info and cond.startswith("c"):
        return "no body"
    if cond in ("c3_stereo", "c4_stereo_robotref", "c5_demo", "c8_stereo_depthsnap"):
        if "masks_ok=0" in info:
            return "no mask"
        if "stereo_ok=0" in info:
            return "stereo failed"
    return "missing"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("runs/a5"))
    ap.add_argument("--scenes", nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--extra-conds", nargs="*", default=[], help="extra conditions, e.g. c6_mono_focal (by-eye table)")
    ap.add_argument("--conds", nargs="*", default=None, help="replace the condition list (recon fixes: c1_mono c7_mono_prior ...)")
    a = ap.parse_args()
    CONDS[:] = (a.conds if a.conds else CONDS) + a.extra_conds
    res = {}
    for sc in a.scenes:
        d = a.root / sc
        info = (d / "frames.txt").read_text() if (d / "frames.txt").exists() else "no chain run"
        res[sc] = {"info": info, "cells": {}}
        for c in CONDS:
            for A in ("none", "weld"):
                rd = d / "replay" / f"{c}-{A}"
                res[sc]["cells"][f"{c}-{A}"] = classify(rd) if (rd / "replay.json").exists() else \
                    {"mode": "not run", "why": why_not_run(info, c)}
    lines = ["| episode | " + " | ".join(c for c in CONDS) + " |", "|---" * (len(CONDS) + 1) + "|"]
    tot = {f"{c}-{A}": [0, 0] for c in CONDS for A in ("none", "weld")}
    for sc, v in res.items():
        cells = []
        for c in CONDS:
            pr = []
            for A in ("none", "weld"):
                x = v["cells"][f"{c}-{A}"]
                tot[f"{c}-{A}"][1] += 1  # every episode counts; not run = not a success
                if x["mode"] != "not run":
                    tot[f"{c}-{A}"][0] += x["success"]
                pr.append("S" if x["mode"] == "success" else
                          (f"not run ({x['why']})" if x["mode"] == "not run" else f"{x['mode']} ({x['grasp_dist_cm']} cm)"))
            cells.append(" / ".join(pr))
        lines.append(f"| {sc} | " + " | ".join(cells) + " |")
    lines.append("| **success, plain / assist** | " + " | ".join(
        f"{tot[c + '-none'][0]} of {tot[c + '-none'][1]} / {tot[c + '-weld'][0]} of {tot[c + '-weld'][1]}" for c in CONDS) + " |")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".json").write_text(json.dumps({"totals": tot, "episodes": res}, indent=1))
    a.out.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

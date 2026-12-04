"""Whole-video evaluation: IoU of each object's visible pixels against its SAM 3 mask in OTHER frames of the clip.

A depth or size error that is invisible from the input camera shows up from another viewpoint. Frames given here
should be held out of w2_multiview_fit.py's --fit-frames. Cameras as in w2_multiview_fit.cameras (DA3 poses); exact
z-buffered triangle rendering (g_select.label_image, 448x252). Masks: w1_track_masks.py (SAM 3, auto, not checked
by hand). An object with no mask in a frame is not scored there (counted in n_missing_mask).
--settled: poses from <run>/6_settle/search/traj.npz (last frame) applied to <run>/5_bg/scene_spec.json.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from g_select import label_image
from w2_multiview_fit import cameras


def load(spec_path, settled_run=None):
    sp = json.loads(Path(spec_path).read_text())
    if settled_run:
        q = np.load(Path(settled_run) / "6_settle/search/traj.npz")["qpos"][-1]
        for i, o in enumerate(sp["objects"]):
            o["init_pos"], o["init_quat_wxyz"] = q[7 * i: 7 * i + 3].tolist(), q[7 * i + 3: 7 * i + 7].tolist()
    return sp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", nargs="+", required=True, help="scene_spec.json, or a g_pipeline run dir with --settled")
    ap.add_argument("--names", nargs="+", required=True)
    ap.add_argument("--settled", nargs="*", default=[], help="names whose --spec is a run dir to read settled poses from")
    ap.add_argument("--masks", required=True, type=Path)
    ap.add_argument("--frames", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    mz = np.load(args.masks / "masks.npz")
    frames = [int(x) for x in args.frames.split(",")]
    rep = {"frames": frames, "masks": str(args.masks), "metric": "IoU(visible pixels, SAM 3 mask), 448x252", "runs": {}}
    for sp_path, name in zip(args.spec, args.names):
        sp = load(Path(sp_path) / "5_bg/scene_spec.json", sp_path) if name in args.settled else load(sp_path)
        cams = cameras(sp)
        per, miss = {}, 0
        for b in frames:
            K, c2w = cams[b]
            lab = label_image(sp["objects"], K, c2w)
            for i, o in enumerate(sp["objects"]):
                k = f"f{b}_{o['iter']}"
                if k not in mz.files:
                    miss += 1
                    continue
                vis, m = lab == i, mz[k]
                per[f"{o['label']}@f{b}"] = round(float((vis & m).sum() / max((vis | m).sum(), 1)), 4)
        rep["runs"][name] = {"per_object_frame": per, "mean": round(float(np.mean(list(per.values()))), 4) if per else None,
                             "n_scored": len(per), "n_missing_mask": miss}
        print(name, rep["runs"][name]["mean"], per, flush=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()

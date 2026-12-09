"""A5 condition c6: monocular scene with DA3's focal length replaced by the camera's known one.

DA3-Nested (SimFoundry stage 2) scales its metric depth by the focal length it *predicts*
(deps/Depth-Anything-3/src/depth_anything_3/utils/alignment.py:118 apply_metric_scaling: depth * f_pred / 300, f = mean
of fx, fy), then least-squares-aligns the any-view depth to it, so the scene's depth is proportional to f_pred. Known
intrinsics passed to DA3 without extrinsics are ignored (model/da3.py: the camera encoder runs only if extrinsics is
not None). The correction is therefore a scene scale s_K = f_known / mean_over_frames(f_pred), both at DA3's
resolution. Uses only the camera's calibration (KarlP intrinsics), not the robot or the demo.
Usage: a5_focal_fix.py --scene-dir <SimFoundry Data/scene> --episode-dir <ep> --karlp <dir> [--robot-check <mono_check.json> <da3 results.npz>] --out <json>
"""
import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("--scene-dir", type=Path, required=True)
ap.add_argument("--episode-dir", type=Path, required=True)
ap.add_argument("--karlp", type=Path, required=True)
ap.add_argument("--robot-check", nargs=2, type=Path, help="mono_check.json and the 3-frame DA3 results.npz of the same episode")
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()
meta = json.loads(next(a.episode_dir.glob("metadata_*.json")).read_text()); uuid = meta["uuid"]
ext = json.loads((a.karlp / "cam2base_extrinsics.json").read_text())[uuid]
serial = [k for k in ext if k.isdigit()][0]
intr = json.loads((a.karlp / "intrinsics.json").read_text())[uuid][serial]
fx, cx, fy, cy = intr["cameraMatrix"]; W0, H0 = intr["width"], intr["height"]

def focal_ratio(npz):
    z = np.load(npz); _, H, W = z["depth"].shape
    f_known = (fx * W / W0 + fy * H / H0) / 2
    f_pred = (z["intrinsics"][:, 0, 0] + z["intrinsics"][:, 1, 1]) / 2
    return f_known, f_pred, (H, W)

fk, fp, hw = focal_ratio(a.scene_dir / "s2_da/da/exports/npz/results.npz")
frame = sorted((a.scene_dir / "s1_video").rglob("frame_*.png"))[0]
out = {"scene_dir": str(a.scene_dir), "camera": serial, "known_fx_fy_full": [fx, fy], "full_size": [W0, H0],
       "scene_frame_size": list(Image.open(frame).size), "da3_res_hw": list(hw),
       "f_known_at_da3_res": round(float(fk), 2), "f_pred_per_frame": [round(float(x), 2) for x in fp],
       "s_K": round(float(fk / fp.mean()), 4)}
if a.robot_check:
    mc = json.loads(a.robot_check[0].read_text())
    fk3, fp3, _ = focal_ratio(a.robot_check[1])
    r = fk3 / fp3.mean()
    out["robot_check"] = {"f_pred_3frame_call": [round(float(x), 2) for x in fp3], "s_K_3frame_call": round(float(r), 4),
                          "robot_depth_over_render_after_fix": {k: round(float(v["mono_over_render_median"] * r), 3)
                                                                 for k, v in mc["robot"].items()}}
assert out["scene_frame_size"] == [W0, H0], f"scene frames {out['scene_frame_size']} != calibrated size {(W0, H0)}"
a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(json.dumps(out, indent=1, default=float)); print(json.dumps(out, indent=1, default=float))

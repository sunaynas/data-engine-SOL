"""Task R4: per-object mask IoU of a MuJoCo scene, rendered from the input camera, against the shared reference masks.

Renders MuJoCo segmentation (visible pixels per body, so occlusion is handled the same way the reference masks
see it) at the camera's own resolution, downsamples nearest to 960x540, and scores IoU per reference object.
Scored at the reconstructed pose (qpos0) and, if --traj is given, at the last frame of the settle.
MuJoCo only (no trimesh).
"""
import os

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("MUJOCO_EGL_DEVICE_ID", "0")
import argparse
import json
import sys
from pathlib import Path

import mujoco
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric

COLS = np.array([(230, 25, 75), (60, 180, 75), (0, 130, 200), (255, 225, 25), (240, 50, 230), (245, 130, 48), (70, 240, 240)])


def seg_render(m, d, cam="input"):
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, cam)
    W, H = m.cam_resolution[cid]
    r = mujoco.Renderer(m, int(H), int(W))
    r.enable_segmentation_rendering()
    r.update_scene(d, camera=cam)
    seg = r.render().copy()
    r.disable_segmentation_rendering()
    rgb = r.render().copy()
    r.close()
    geom = np.where(seg[..., 1] == int(mujoco.mjtObj.mjOBJ_GEOM), seg[..., 0], -1)
    body = np.where(geom >= 0, m.geom_bodyid[np.clip(geom, 0, None)], -1)
    return body, rgb


def score(m, d, bodies, ref, out_png, frame):
    body, rgb = seg_render(m, d)
    rows = {}
    small = np.array(Image.fromarray(body.astype(np.int32)).resize((960, 540), Image.NEAREST))
    over = np.array(Image.open(frame).convert("RGB").resize((960, 540))).astype(float)
    for k, (label, bname) in enumerate(bodies.items()):
        bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, bname)
        pm = small == bid
        key = label.replace(" ", "_")
        if key in ref:
            g = ref[key]
            inter, union = (pm & g).sum(), (pm | g).sum()
            rows[label] = {"body": bname, "iou": round(float(inter / union), 3) if union else 0.0,
                           "pred_px": int(pm.sum()), "ref_px": int(g.sum())}
        else:
            rows[label] = {"body": bname, "iou": None, "pred_px": int(pm.sum()), "ref_px": None, "note": "no reference object"}
        over[pm] = 0.4 * over[pm] + 0.6 * COLS[k % len(COLS)]
    for key, g in ref.items():  # reference outlines in white
        e = g & ~np.pad(g, 1, mode="edge")[2:, 1:-1] | g & ~np.pad(g, 1, mode="edge")[:-2, 1:-1] | g & ~np.pad(g, 1, mode="edge")[1:-1, 2:] | g & ~np.pad(g, 1, mode="edge")[1:-1, :-2]
        over[e] = 255
    Image.fromarray(over.astype(np.uint8)).save(out_png)
    Image.fromarray(rgb).save(str(out_png).replace("_overlay", "_render"))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, type=Path)
    ap.add_argument("--traj", type=Path)
    ap.add_argument("--bodies", required=True, help='JSON label -> body name, label as in the reference set')
    ap.add_argument("--ref", default="runs/r4-compare/ref_masks_960x540.npz")
    ap.add_argument("--frame", required=True)
    ap.add_argument("--method", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    ref = dict(np.load(args.ref))
    bodies = json.loads(args.bodies)
    m = mujoco.MjModel.from_xml_path(str(args.model))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    res = {"method": args.method, "model": str(args.model), "reconstructed": score(m, d, bodies, ref, args.out / f"{args.method}_recon_overlay.png", args.frame)}
    if args.traj:
        d.qpos[:] = np.load(args.traj)["qpos"][-1]
        mujoco.mj_forward(m, d)
        res["after_settle"] = score(m, d, bodies, ref, args.out / f"{args.method}_settled_overlay.png", args.frame)
    for when in ("reconstructed", "after_settle"):
        if when in res:
            ious = [r["iou"] for r in res[when].values() if r["iou"] is not None]
            res[f"{when}_mean_iou_over_{len(ref)}_refs"] = round(float(np.sum(ious) / len(ref)), 3)
            metric(args.out, f"R4.iou.{when}", args.method, "mean_iou_over_refs", res[f"{when}_mean_iou_over_{len(ref)}_refs"])
    (args.out / f"{args.method}_iou.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

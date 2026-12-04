"""Whole-video step 1: each reconstructed object's mask in the other frames of the clip (simfoundry env, GPU).

SimFoundry's stage 2 (Depth Anything 3) already estimated depth AND camera poses for all subsampled frames
(s2_da/da/exports/npz/results.npz: extrinsics = world-to-camera, OpenCV, 3x4; checked Dec 4 by warping frame 2 into
frame 0: median depth disagreement 3.1% with this convention, 55% with the inverse). Only the input frame was used.

For every object of a scene_spec (its stage-5 mask on the input frame) and every other frame b:
  hint   the input-frame mask warped into frame b with DA3 depth + poses (only used to pick WHICH instance)
  mask   SAM 3 on frame b with the object's label as the text prompt; the instance with the highest IoU against the
         hint is kept if that IoU >= MIN_HINT_IOU, else the object has no mask in frame b (recorded, not dropped).
The kept mask's shape comes from the image, not from DA3 depth, so it can check the reconstruction's 3D placement.
Frames where the hint is < MIN_HINT_PX pixels (object out of view) are skipped. Writes masks.npz (key f<b>_<iter>,
448x252 bool), masks.json (per frame/object: chosen score, hint IoU, all candidates) and overlay_f<b>.png.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation

from g_background import H0, W0, frame_crop_box

MIN_HINT_IOU = 0.2
MIN_HINT_PX = 150
DEPTH_TOL = 0.05  # relative: a warped pixel counts as visible in frame b if its depth agrees with b's DA3 depth


def h(E):
    M = np.eye(4)
    M[:3] = E
    return M


def input_mask(scene_dir, it):
    mp = Image.open(Path(scene_dir) / f"s5_scene/removal_mask/{it}.png").convert("L")
    x0, y0, x1, y1 = frame_crop_box(*mp.size)
    return np.asarray(mp.crop((x0, y0, x1, y1)).resize((W0, H0), Image.BILINEAR)) > 127


def warp(mask, a, b, D, E, K):
    """input-frame mask -> frame b (448x252), keeping only pixels whose depth agrees with frame b (not occluded)."""
    v, u = np.nonzero(mask)
    d = D[a][v, u]
    X = np.stack([(u - K[a][0, 2]) / K[a][0, 0] * d, (v - K[a][1, 2]) / K[a][1, 1] * d, d], -1)
    Xb = (h(E[b]) @ np.linalg.inv(h(E[a])) @ np.c_[X, np.ones(len(X))].T).T[:, :3]
    z = Xb[:, 2]
    ub, vb = K[b][0, 0] * Xb[:, 0] / z + K[b][0, 2], K[b][1, 1] * Xb[:, 1] / z + K[b][1, 2]
    ok = (z > 0) & (ub >= 0) & (ub < W0 - 0.5) & (vb >= 0) & (vb < H0 - 0.5)
    ui, vi = np.round(ub[ok]).astype(int).clip(0, W0 - 1), np.round(vb[ok]).astype(int).clip(0, H0 - 1)
    vis = np.abs(D[b][vi, ui] - z[ok]) / z[ok] < DEPTH_TOL
    out = np.zeros((H0, W0), bool)
    out[vi[vis], ui[vis]] = True
    return binary_dilation(out, iterations=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path, help="scene_spec.json (objects with iter, label)")
    ap.add_argument("--frames", default=None, help="comma list of frame indices (default: all but the input frame)")
    ap.add_argument("--conf", type=float, default=0.3)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(args.spec.read_text())
    sd = Path(spec["scene_dir"])
    a = int(spec["img_idx"])
    z = np.load(sd / "s2_da/da/exports/npz/results.npz")
    D, E, K = z["depth"], z["extrinsics"], z["intrinsics"]
    files = sorted((sd / "s1_video/frames_subsampled_15").glob("*.png"))
    assert len(files) == len(D), (len(files), D.shape)
    frames = [int(x) for x in args.frames.split(",")] if args.frames else [b for b in range(len(D)) if b != a]
    from simfoundry.models.sam_v3_gmask import SAM3
    sam = SAM3(confidence_threshold=args.conf)
    masks, log = {}, {"input_frame": a, "min_hint_iou": MIN_HINT_IOU, "conf": args.conf, "frames": {}}
    objs = [(o["iter"], o["label"]) for o in spec["objects"]]
    for b in frames:
        img = Image.open(files[b]).convert("RGB")
        fl = log["frames"][str(b)] = {"file": files[b].name}
        over = np.asarray(img.resize((W0, H0))).astype(float) * 0.5
        for k, (it, lab) in enumerate(objs):
            hint = warp(input_mask(sd, it), a, b, D, E, K)
            rec = fl[it] = {"label": lab, "hint_px": int(hint.sum())}
            if hint.sum() < MIN_HINT_PX:
                rec["status"] = "out of view"
                continue
            m, bx, sc = sam.predict_segmentation(img, lab)
            cands = []
            for mm, s in zip(m, sc):
                ms = np.asarray(Image.fromarray(mm[0].astype(np.uint8) * 255).resize((W0, H0), Image.NEAREST)) > 127
                cands.append((float((ms & hint).sum() / max((ms | hint).sum(), 1)), float(s), ms))
            rec["candidates"] = [{"hint_iou": round(c[0], 3), "score": round(c[1], 3), "px": int(c[2].sum())} for c in cands]
            best = max(cands, key=lambda c: c[0]) if cands else None
            if best is None or best[0] < MIN_HINT_IOU:
                rec["status"] = "no matching instance"
                continue
            rec.update(status="ok", hint_iou=round(best[0], 3), score=round(best[1], 3), px=int(best[2].sum()))
            masks[f"f{b}_{it}"] = best[2]
            col = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 0], [255, 0, 255], [0, 255, 255]][k % 6])
            over[best[2]] = over[best[2]] * 0.4 + col * 0.6
        Image.fromarray(over.clip(0, 255).astype(np.uint8)).save(args.out / f"overlay_f{b}.png")
        print(b, {it: (r.get("status"), r.get("hint_iou")) for it, r in fl.items() if it != "file"}, flush=True)
    np.savez_compressed(args.out / "masks.npz", **masks)
    (args.out / "masks.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()

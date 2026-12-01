"""R3: SAM 3 masks of the environment surfaces (counter top, wall / backsplash) on one frame, for trimming the
fitted planes in probes/r3_env_fit.py. Run in the simfoundry env (SimFoundry's SAM 3 wrapper, real sam3.pt).

Each surface is the union of the masks returned for its prompts (confidence >= --conf); every prompt's detections are
recorded in env_masks.json so the choice is auditable. Writes env_masks.npz (bool masks at the frame's resolution)
and env_masks_overlay.png (checked by eye).
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

# one fixed list for every scene (kitchens and tabletops alike); the Nov 23 list was written for EPIC frame 1096:
# counter: countertop, kitchen counter, counter, sink, draining board; wall: backsplash, tiled wall, wall
PROMPTS = {
    "counter": ["table", "desk", "countertop", "counter"],
    "wall": ["wall", "backsplash"],
    "hand": ["hand", "arm"],  # the person: cut out of the background mesh (probes/g_background.py), never a support
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True)
    ap.add_argument("--conf", type=float, default=0.5)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    from simfoundry.models.sam_v3_gmask import SAM3

    img = Image.open(args.frame).convert("RGB")
    sam = SAM3(confidence_threshold=args.conf)
    masks, log = {}, {}
    for surf, prompts in PROMPTS.items():
        u = np.zeros((img.height, img.width), bool)
        for p in prompts:
            m, b, s = sam.predict_segmentation(img, p)
            log[p] = [{"score": round(float(x), 3), "box_xyxy": [int(v) for v in bb], "px": int(mm[0].sum())}
                      for x, bb, mm in zip(s, b, m)]
            for mm in m:
                u |= mm[0].astype(bool)
        masks[surf] = u
    np.savez_compressed(args.out / "env_masks.npz", **masks)
    (args.out / "env_masks.json").write_text(json.dumps(
        {"frame": args.frame, "size_wh": [img.width, img.height], "conf": args.conf, "prompts": PROMPTS,
         "detections": log, "pixels": {k: int(v.sum()) for k, v in masks.items()}}, indent=1))
    a = np.array(img).astype(float)
    for k, col in (("counter", (40, 90, 220)), ("wall", (230, 120, 20))):
        a[masks[k]] = 0.45 * a[masks[k]] + 0.55 * np.array(col)
    Image.fromarray(a.astype(np.uint8)).save(args.out / "env_masks_overlay.png")
    print(json.dumps({k: [(d["score"], d["px"]) for d in v] for k, v in log.items()}))


if __name__ == "__main__":
    main()

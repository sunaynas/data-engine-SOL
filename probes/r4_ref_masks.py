"""Task R4: one shared set of reference masks for frame 1096 (960x540), checked by eye.

Board, rice cooker, wok: the Nov 6 SAM 2.1 video tracks (runs/a-recon-sam2gdino/tracks/masks_960w.npz, clip
frame 46 = source 1096). Colander and dish rack were not tracked on Nov 6; they get SAM 2.1 image masks here from
box + point prompts picked by eye on the frame (listed below, so the prompts are part of the record).
Run in the simfoundry env (transformers 5.20.2, Sam2Model).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import Sam2Model, Sam2Processor

SAM2 = ("facebook/sam2.1-hiera-large", "665f8e2ad61cf5f53d65644ff27c8ee525124610")
# (box xyxy, positive points, negative points), pixels in the 960x540 frame, picked by eye
PROMPTS = {
    "colander": ([355, 125, 535, 275], [[440, 185], [400, 230], [500, 220]], [[470, 300]]),
    "dish rack": ([272, 170, 578, 412], [[300, 335], [470, 400], [555, 195], [330, 300]], [[450, 300], [440, 190]]),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True)
    ap.add_argument("--tracks", default="runs/a-recon-sam2gdino/tracks/masks_960w.npz")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    img = Image.open(args.frame).convert("RGB").resize((960, 540))
    tr = np.load(args.tracks)
    i = list(tr["frame_idx"]).index(46)
    masks = {str(l): tr["masks"][i, k] for k, l in enumerate(tr["labels"]) if str(l) in ("cutting board", "rice cooker", "wok")}
    proc = Sam2Processor.from_pretrained(SAM2[0], revision=SAM2[1])
    model = Sam2Model.from_pretrained(SAM2[0], revision=SAM2[1]).to("cuda").eval()
    scores = {}
    for name, (box, pos, neg) in PROMPTS.items():
        pts = pos + neg
        inp = proc(images=img, input_boxes=[[box]], input_points=[[pts]], input_labels=[[[1] * len(pos) + [0] * len(neg)]],
                   return_tensors="pt").to("cuda")
        with torch.no_grad():
            out = model(**inp, multimask_output=False)
        m = proc.post_process_masks(out.pred_masks.cpu(), inp["original_sizes"].cpu())[0][0, 0].numpy().astype(bool)
        masks[name] = m
        scores[name] = float(out.iou_scores[0, 0, 0])
    np.savez_compressed(args.out / "ref_masks_960x540.npz", **{k.replace(" ", "_"): v for k, v in masks.items()})
    (args.out / "ref_masks.json").write_text(json.dumps({
        "frame": args.frame, "size": [960, 540], "source_frame": 1096,
        "from_tracks": ["cutting board", "rice cooker", "wok"], "sam2": SAM2, "prompts": PROMPTS,
        "sam2_predicted_iou": scores, "pixels": {k: int(v.sum()) for k, v in masks.items()},
        "peak_torch_gpu_mib": round(torch.cuda.max_memory_allocated() / 2**20)}, indent=1))
    a = np.array(img).astype(float)
    cols = {"cutting board": (255, 0, 0), "rice cooker": (0, 255, 0), "wok": (0, 0, 255), "colander": (255, 255, 0), "dish rack": (255, 0, 255)}
    for k, m in masks.items():
        a[m] = 0.45 * a[m] + 0.55 * np.array(cols[k])
    Image.fromarray(a.astype(np.uint8)).save(args.out / "ref_masks_overlay.png")
    print(json.dumps(scores))


if __name__ == "__main__":
    main()

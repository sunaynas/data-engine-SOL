"""Task A: Grounding DINO boxes on one seed frame -> SAM 2.1 video tracking through clip_A_task -> overlay image.

SimFoundry's stages are single-frame (video=False), so these tracks are not read by stage 4+; they are the evidence
that the stand-in follows the objects through the clip. Run in the simfoundry env with SIMFOUNDRY_SEGMENTER unset.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont
from torchvision.io import read_video
from torchvision.ops import nms
from transformers import (GroundingDinoForObjectDetection, GroundingDinoProcessor, Sam2VideoModel, Sam2VideoProcessor)

sys.path.insert(0, str(Path(__file__).parent))
from run_manifest import metric

GDINO = ("IDEA-Research/grounding-dino-base", "12bdfa3120f3e7ec7b434d90674b3396eccf88eb")
SAM2 = ("facebook/sam2.1-hiera-large", "665f8e2ad61cf5f53d65644ff27c8ee525124610")
CLIP_FIRST_SOURCE_FRAME = 1050
PROMPTS = ["cutting board", "rice cooker", "colander", "wok", "dish rack", "sink", "counter"]
COLORS = [(50, 220, 50), (240, 60, 60), (70, 130, 255), (250, 190, 30), (200, 80, 240), (40, 220, 220), (255, 130, 40)]


@torch.no_grad()
def detect(frame, device, box_threshold=0.3, text_threshold=0.25):
    proc = GroundingDinoProcessor.from_pretrained(GDINO[0], revision=GDINO[1])
    model = GroundingDinoForObjectDetection.from_pretrained(GDINO[0], revision=GDINO[1]).to(device).eval()
    H, W = frame.shape[:2]
    objects = []
    for prompt in PROMPTS:
        inputs = proc(images=Image.fromarray(frame), text=[[prompt]], return_tensors="pt").to(device)
        det = proc.post_process_grounded_object_detection(model(**inputs), inputs["input_ids"], threshold=box_threshold,
                                                          text_threshold=text_threshold, target_sizes=[(H, W)])[0]
        keep = nms(det["boxes"], det["scores"], 0.7)
        if len(keep):  # highest-scoring instance per prompt
            i = keep[det["scores"][keep].argmax()]
            objects.append({"label": prompt, "box": det["boxes"][i].tolist(), "score": float(det["scores"][i])})
        else:
            objects.append({"label": prompt, "box": None, "score": None})
    del model
    torch.cuda.empty_cache()
    return objects


@torch.no_grad()
def track(frames, objects, seed, device):
    proc = Sam2VideoProcessor.from_pretrained(SAM2[0], revision=SAM2[1])
    model = Sam2VideoModel.from_pretrained(SAM2[0], revision=SAM2[1]).to(device, dtype=torch.bfloat16).eval()
    session = proc.init_video_session(video=frames, inference_device=device, video_storage_device="cpu",
                                      inference_state_device="cpu", dtype=torch.bfloat16)
    found = [o for o in objects if o["box"]]
    ids = list(range(1, len(found) + 1))
    proc.add_inputs_to_inference_session(session, frame_idx=seed, obj_ids=ids,
                                         input_boxes=[[o["box"] for o in found]])
    masks = {}
    for reverse in (False, True):
        for out in model.propagate_in_video_iterator(session, start_frame_idx=seed, reverse=reverse):
            m = proc.post_process_masks([out.pred_masks], original_sizes=[[session.video_height, session.video_width]],
                                        binarize=True)[0]
            masks[out.frame_idx] = m[:, 0].cpu().numpy().astype(bool)  # (obj, H, W)
    return found, masks


def overlay(frame, found, frame_masks, title):
    img = frame.astype(np.float32)
    for o, m, c in zip(found, frame_masks, COLORS_BY(found)):
        img[m] = img[m] * 0.45 + np.array(c) * 0.55
    pil = Image.fromarray(img.astype(np.uint8))
    d = ImageDraw.Draw(pil)
    font = ImageFont.load_default(size=max(14, frame.shape[1] // 55))
    d.text((8, 6), title, fill="white", stroke_width=2, stroke_fill="black", font=font)
    for o, m, c in zip(found, frame_masks, COLORS_BY(found)):
        ys, xs = np.nonzero(m)
        if len(xs):
            d.text((int(np.median(xs)), int(np.median(ys))), o["label"], fill=c, stroke_width=2, stroke_fill="black",
                   font=font, anchor="mm")
    return pil


def COLORS_BY(found):
    return [COLORS[PROMPTS.index(o["label"])] for o in found]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--seed-source-frame", type=int, default=1096)
    ap.add_argument("--reseed-source-frame", type=int, default=1330,
                    help="SAM 2 does not re-acquire an object that left view; detect again here and track to the clip end")
    ap.add_argument("--show-source-frames", type=int, nargs="+", default=[1096, 1142, 1170, 1330])
    ap.add_argument("--width", type=int, default=960)
    args = ap.parse_args()
    device = "cuda"
    t0 = time.time()
    video = read_video(args.video, pts_unit="sec", output_format="THWC")[0].numpy()
    H0, W0 = video.shape[1:3]
    H = int(H0 * args.width / W0)
    small = torch.nn.functional.interpolate(torch.from_numpy(video).permute(0, 3, 1, 2).float(), size=(H, args.width),
                                            mode="bilinear", align_corners=False).clamp(0, 255).byte().permute(0, 2, 3, 1).numpy()
    del video
    seed = args.seed_source_frame - CLIP_FIRST_SOURCE_FRAME
    objects = detect(small[seed], device)
    found, masks = track(list(small), objects, seed, device)
    # Second, separate track over the later part of the clip, after the first tracks have died.
    seed2 = args.reseed_source_frame - CLIP_FIRST_SOURCE_FRAME
    objects2 = detect(small[seed2], device)
    found2, masks2 = track(list(small[seed2 - 40:]), objects2, 40, device)
    masks2 = {i + seed2 - 40: m for i, m in masks2.items()}
    wall = time.time() - t0
    peak = torch.cuda.max_memory_allocated() // 2**20

    run = Path(args.run_dir)
    (run / "tracks").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(run / "tracks/masks_960w.npz", labels=[o["label"] for o in found],
                        frame_idx=sorted(masks), masks=np.stack([masks[i] for i in sorted(masks)]))
    np.savez_compressed(run / "tracks/masks_960w_reseed.npz", labels=[o["label"] for o in found2],
                        frame_idx=sorted(masks2), masks=np.stack([masks2[i] for i in sorted(masks2)]))
    presence = {o["label"]: float(np.mean([masks[i][k].any() for i in sorted(masks)])) for k, o in enumerate(found)}
    summary = {"seed_source_frame": args.seed_source_frame, "objects": objects, "frames_tracked": len(masks),
               "frames_in_clip": len(small), "reseed_source_frame": args.reseed_source_frame, "reseed_objects": objects2,
               "reseed_frames_tracked": len(masks2), "fraction_frames_with_nonempty_mask": presence, "wall_s": round(wall, 1),
               "peak_torch_gpu_mib": peak, "gdino": GDINO, "sam2": SAM2}
    (run / "tracks/summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    for o in objects:
        metric(run, "A.masks", o["label"], "seed_detection_score", o["score"])
        metric(run, "A.masks", o["label"], "fraction_frames_with_nonempty_mask", presence.get(o["label"], 0.0))

    panels = []
    for s in args.show_source_frames:
        i = s - CLIP_FIRST_SOURCE_FRAME
        if s >= args.reseed_source_frame:
            panels.append(overlay(small[i], found2, masks2[i], f"source frame {s} (detected again at {args.reseed_source_frame})"))
        else:
            panels.append(overlay(small[i], found, masks[i], f"source frame {s} (track from {args.seed_source_frame})"))
    sheet = Image.new("RGB", (2 * args.width, 2 * H))
    for i, p in enumerate(panels):
        sheet.paste(p, ((i % 2) * args.width, (i // 2) * H))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.out)


if __name__ == "__main__":
    main()

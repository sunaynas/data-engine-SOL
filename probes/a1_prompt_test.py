"""A1: which SAM 3 text prompt finds the real gripper. Choice rule (fixed before any sim/real comparison): the prompt
with the most frames detected (any instance overlapping the sim robot dilated 40 px), confirmed by eye on overlays of
steps 20, 57, 100; ties -> the earlier prompt in the list. Does not look at IoU with the sim gripper.
Runs every 5th step of an episode for each prompt; writes counts and overlays. simfoundry env, GPU."""
import argparse
import json
from pathlib import Path

import imageio
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation

PROMPTS = ["robot gripper", "gripper", "robotic gripper", "parallel gripper", "robot hand", "gripper fingers", "claw"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", type=Path, required=True)
    ap.add_argument("--render", type=Path, required=True)
    ap.add_argument("--conf", type=float, default=0.3)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rj = json.loads(a.render.with_suffix(".json").read_text())
    z = np.load(a.render)
    T, n, H, W = z["shape"]
    i0 = int(np.argmin(np.abs(z["thetas"])))
    hint_all = np.unpackbits(z["grip"][:, i0], axis=-1)[..., :W].astype(bool) | np.unpackbits(z["arm"], axis=-1)[..., :W].astype(bool)
    reader = imageio.get_reader(a.episode_dir / "recordings/MP4" / f"{rj['serial']}.mp4", "ffmpeg")
    from simfoundry.models.sam_v3_gmask import SAM3
    sam = SAM3(confidence_threshold=a.conf)
    steps = list(range(0, T, 5))
    res = {p: {"detected": 0, "n": len(steps), "px": []} for p in PROMPTS}
    for k in steps:
        img = Image.fromarray(reader.get_data(k))
        hint = binary_dilation(hint_all[k], np.ones((3, 3), bool), iterations=40)
        for p in PROMPTS:
            m, _, sc = sam.predict_segmentation(img, p)
            best, bo = None, 0
            for mm in m:
                ms = np.asarray(Image.fromarray(mm[0].astype(np.uint8) * 255).resize((W, H), Image.NEAREST)) > 127
                if (ms & hint).sum() > bo:
                    best, bo = ms, (ms & hint).sum()
            if best is not None:
                res[p]["detected"] += 1
                res[p]["px"].append(int(best.sum()))
                if k in (20, 55, 100):
                    im = np.asarray(img.resize((W, H))).astype(float)
                    im[best] = 0.5 * im[best] + 0.5 * np.array([255, 0, 255])
                    Image.fromarray(im.astype(np.uint8)).save(a.out / f"{a.episode_dir.name}_{p.replace(' ', '_')}_{k:03d}.jpg")
    for p in PROMPTS:
        res[p]["median_px"] = float(np.median(res[p]["px"])) if res[p]["px"] else 0
        del res[p]["px"]
    (a.out / f"{a.episode_dir.name}_prompts.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
